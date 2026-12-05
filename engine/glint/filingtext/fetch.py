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

import os
import tempfile
from dataclasses import asdict, dataclass
from datetime import date
from pathlib import Path
from typing import Any

import orjson

from glint.core.errors import SourceError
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
    missing: str | None = None  # why an exhibit couldn't be fetched; retried on the next run


@dataclass(frozen=True)
class FetchedFiling:
    filing: FilingRef
    folder: Path
    documents: list[FetchedDocument]  # the primary document first

    @property
    def complete(self) -> bool:
        return all(d.missing is None and (self.folder / d.name).exists() for d in self.documents)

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
        docs = [
            FetchedDocument(x["name"], x["type"], x["description"], x.get("missing"))
            for x in d["documents"]
        ]
        return FetchedFiling(filing, folder, docs)


def write_atomic(path: Path, data: bytes) -> None:
    """Write via a uniquely named temp file in the same folder, so two runs never share one."""
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".", suffix=".part")
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
        Path(tmp).replace(path)
    finally:
        Path(tmp).unlink(missing_ok=True)


def filing_folder(raw_dir: Path, filing: FilingRef) -> Path:
    return raw_dir / TEXT_DIR / filing.cik / filing.accession


async def _get(gateway: SecGateway, url: str, dest: Path) -> None:
    if dest.exists():
        return
    await gateway.download(url, dest)
    dest.with_name(dest.name + ".meta.json").unlink(missing_ok=True)  # immutable: no revalidation


def cached_filing(raw_dir: Path, filing: FilingRef) -> FetchedFiling | None:
    """The filing's folder when every document is already there (nothing to fetch)."""
    folder = filing_folder(raw_dir, filing)
    if not (folder / MANIFEST).exists():
        return None
    cached = FetchedFiling.from_folder(folder)
    return cached if cached.complete else None


async def fetch_filing(gateway: SecGateway, raw_dir: Path, filing: FilingRef) -> FetchedFiling:
    """Download the filing's primary document (and, for a 40-F, its EX-99 exhibits).

    The primary document must arrive. An exhibit that can't be fetched (404, retries exhausted)
    is recorded as missing with the reason and fetched again on the next run; the rest of the
    filing is still read."""
    folder = filing_folder(raw_dir, filing)
    manifest = folder / MANIFEST
    cached = cached_filing(raw_dir, filing)
    if cached is not None:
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
            try:
                await _get(gateway, filing.document_url(e.document), folder / e.document)
            except SourceError as exc:
                log_event(
                    log, "filing_text_exhibit_missing", document=e.document, error=exc.message
                )
                docs.append(FetchedDocument(e.document, e.type, e.description, exc.message))
                continue
            docs.append(FetchedDocument(e.document, e.type, e.description))
    fetched = FetchedFiling(filing, folder, docs)
    write_atomic(manifest, fetched.manifest_json())
    log_event(log, "filing_text_fetched", accession=filing.accession, documents=len(docs))
    return fetched
