"""Fetch a filing's documents through the SEC gateway into the raw cache (WT-24 step 1).

Layout, one folder per filing: `<raw>/sec-text/<cik>/<accession>/`
  filing.json          what was fetched: the filing (from the submissions index) and documents
  <primary document>   as SEC serves it
  index.htm            the EDGAR filing index (40-F only: it names the EX-99 exhibits)
  <EX-99 documents>    40-F only
  extract-<version>.json  the extraction, keyed by extractor version (service.py)

A filed document never changes, so a file already in the folder is never fetched again. Every
request goes through `core/http.py`; this module makes none of its own.
"""

from dataclasses import asdict, dataclass
from datetime import date
from pathlib import Path
from typing import Any

import orjson

from glint.core.http import SecGateway
from glint.core.log import get_logger, log_event
from glint.filingtext.locate import FilingRef, IndexEntry, ex99_documents, parse_filing_index

log = get_logger(__name__)

TEXT_DIR = "sec-text"  # next to raw/sec/, like raw/sec-covers/
MANIFEST = "filing.json"
INDEX_FILE = "index.htm"


@dataclass(frozen=True)
class FetchedDocument:
    name: str
    type: str  # "10-K", "EX-99.1", ...
    description: str


@dataclass(frozen=True)
class FetchedFiling:
    filing: FilingRef
    folder: Path
    documents: list[FetchedDocument]  # the primary document first

    def manifest_json(self) -> bytes:
        return orjson.dumps(
            {
                "filing": asdict(self.filing),
                "documents": [asdict(d) for d in self.documents],
            },
            option=orjson.OPT_INDENT_2 | orjson.OPT_SORT_KEYS,
        )

    @staticmethod
    def from_folder(folder: Path) -> "FetchedFiling":
        d: dict[str, Any] = orjson.loads((folder / MANIFEST).read_bytes())
        f = d["filing"]
        filing = FilingRef(
            cik=f["cik"],
            accession=f["accession"],
            form=f["form"],
            filed=date.fromisoformat(f["filed"]),
            report_date=date.fromisoformat(f["report_date"]) if f["report_date"] else None,
            primary_document=f["primary_document"],
        )
        docs = [FetchedDocument(x["name"], x["type"], x["description"]) for x in d["documents"]]
        return FetchedFiling(filing, folder, docs)


def filing_folder(raw_dir: Path, filing: FilingRef) -> Path:
    return raw_dir / TEXT_DIR / filing.cik / filing.accession


async def _get(gateway: SecGateway, url: str, dest: Path) -> None:
    if dest.exists():
        return
    await gateway.download(url, dest)
    dest.with_name(dest.name + ".meta.json").unlink(missing_ok=True)  # immutable: no revalidation


async def fetch_filing(gateway: SecGateway, raw_dir: Path, filing: FilingRef) -> FetchedFiling:
    """Download the filing's primary document (and, for a 40-F, its EX-99 exhibits)."""
    folder = filing_folder(raw_dir, filing)
    manifest = folder / MANIFEST
    if manifest.exists():
        cached = FetchedFiling.from_folder(folder)
        if all((folder / d.name).exists() for d in cached.documents):
            return cached
    folder.mkdir(parents=True, exist_ok=True)
    await _get(
        gateway, filing.document_url(filing.primary_document), folder / filing.primary_document
    )
    docs = [FetchedDocument(filing.primary_document, filing.form, filing.form)]
    if filing.form.startswith("40-F"):
        await _get(gateway, filing.index_url, folder / INDEX_FILE)
        entries: list[IndexEntry] = parse_filing_index((folder / INDEX_FILE).read_bytes())
        for e in ex99_documents(entries):
            await _get(gateway, filing.document_url(e.document), folder / e.document)
            docs.append(FetchedDocument(e.document, e.type, e.description))
    fetched = FetchedFiling(filing, folder, docs)
    tmp = manifest.with_name(manifest.name + ".part")
    tmp.write_bytes(fetched.manifest_json())
    tmp.replace(manifest)
    log_event(log, "filing_text_fetched", accession=filing.accession, documents=len(docs))
    return fetched
