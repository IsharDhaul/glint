"""Fetch an 8-K and its EX-99 exhibits into the raw text cache (WT-65 step 3).

The same layout and manifest as WT-24 (`filingtext/fetch.py`), so one cache serves both:
`<raw>/sec-text/<cik>/<accession>/` holds `filing.json`, the primary document, `index.htm` (the
EDGAR filing index, the only place SEC lists exhibit types) and every HTML EX-99 exhibit.

A filed document never changes, so a file already in the folder is never fetched again. Every
request goes through `core/http.py`. The primary document must arrive; an exhibit that can't be
fetched is recorded as missing with the reason and fetched again on the next run.
"""

from dataclasses import dataclass
from pathlib import Path

from glint.core.errors import SourceError
from glint.core.http import SecGateway
from glint.core.log import get_logger, log_event
from glint.evidence.config import EvidenceConfig
from glint.evidence.release import Exhibit, ReleaseChoice, Unit, choose_release, exhibit_list, units
from glint.filingtext.blocks import DocText, html_to_doctext
from glint.filingtext.fetch import (
    INDEX_FILE,
    FetchedDocument,
    FetchedFiling,
    cached_filing,
    filing_folder,
    write_atomic,
)
from glint.filingtext.locate import FilingRef, ex99_documents, parse_filing_index

log = get_logger(__name__)

MANIFEST = "filing.json"


async def _get(gateway: SecGateway, url: str, dest: Path) -> None:
    if dest.exists():
        return
    await gateway.download(url, dest)
    dest.with_name(dest.name + ".meta.json").unlink(missing_ok=True)  # immutable: no revalidation


def has_exhibit_list(fetched: FetchedFiling) -> bool:
    """WT-24 fetches only a 10-K/10-Q's primary document; an 8-K needs its index read too."""
    return (fetched.folder / INDEX_FILE).exists()


async def fetch_current_report(
    gateway: SecGateway, raw_dir: Path, filing: FilingRef
) -> FetchedFiling:
    """Download an 8-K's primary document, its filing index and its HTML EX-99 exhibits."""
    cached = cached_filing(raw_dir, filing)
    if cached is not None and has_exhibit_list(cached):
        return cached
    folder = filing_folder(raw_dir, filing)
    folder.mkdir(parents=True, exist_ok=True)
    await _get(
        gateway, filing.document_url(filing.primary_document), folder / filing.primary_document
    )
    docs = [FetchedDocument(filing.primary_document, filing.form, filing.form)]
    await _get(gateway, filing.index_url, folder / INDEX_FILE)
    for e in ex99_documents(parse_filing_index((folder / INDEX_FILE).read_bytes())):
        if e.document == filing.primary_document:
            continue
        try:
            await _get(gateway, filing.document_url(e.document), folder / e.document)
        except SourceError as exc:
            log_event(log, "evidence_exhibit_missing", document=e.document, error=exc.message)
            docs.append(FetchedDocument(e.document, e.type, e.description, exc.message))
            continue
        docs.append(FetchedDocument(e.document, e.type, e.description))
    fetched = FetchedFiling(filing, folder, docs)
    write_atomic(folder / MANIFEST, fetched.manifest_json())
    log_event(log, "evidence_current_report_fetched", accession=filing.accession, docs=len(docs))
    return fetched


def cached_current_report(raw_dir: Path, filing: FilingRef) -> FetchedFiling | None:
    """The 8-K's folder when every document, the index included, is already there."""
    cached = cached_filing(raw_dir, filing)
    return cached if cached is not None and has_exhibit_list(cached) else None


# --- the press release of a fetched 8-K -----------------------------------------------------------


def _exhibits(fetched: FetchedFiling) -> list[Exhibit]:
    out: list[Exhibit] = []
    for d in fetched.documents[1:]:
        if not d.type.upper().startswith("EX-99"):
            continue
        path = fetched.folder / d.name
        doc = None if d.missing or not path.exists() else html_to_doctext(path.read_bytes())
        out.append(Exhibit(d, doc))
    return out


@dataclass(frozen=True)
class PressRelease:
    choice: ReleaseChoice
    doc: DocText | None  # None when no exhibit reads as a press release

    def units(self, cfg: EvidenceConfig) -> list[Unit]:
        return [] if self.doc is None else units(self.doc, cfg.guidance.layout_cell_chars)


def press_release(fetched: FetchedFiling, cfg: EvidenceConfig) -> PressRelease:
    """The 8-K's press release: its EX-99 exhibits, chosen by the 8-K's own exhibit list first."""
    exhibits = _exhibits(fetched)
    primary = fetched.folder / fetched.documents[0].name
    listed = exhibit_list(html_to_doctext(primary.read_bytes())) if primary.exists() else None
    choice = choose_release(exhibits, cfg.press_release, listed)
    if choice.document is None:
        return PressRelease(choice, None)
    doc = next(e.doc for e in exhibits if e.document.name == choice.document.name)
    assert doc is not None  # choose_release never picks an exhibit it couldn't read
    return PressRelease(choice, doc)
