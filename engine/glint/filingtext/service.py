"""Ticker to `FilingText` (WT-24 step 4): find the filing, fetch it, extract it, cache the result.

- The company and its filings come from the newest completed SEC bulk download in `raw/sec/`
  (`company_tickers_exchange.json`, `submissions.zip`): run `glint ingest sec` first.
- Documents are fetched once through `core/http.py` (fetch.py).
- The extraction is cached next to the documents as `extract-<extractor version>.json`. The
  version is `EXTRACTOR_VERSION` plus the config file's fingerprint, so a code or config change
  never serves a stale extraction.
"""

from dataclasses import dataclass
from pathlib import Path

import orjson

from glint.core.errors import GlintError
from glint.core.http import SecGateway
from glint.core.paths import Paths
from glint.filingtext.blocks import html_to_doctext
from glint.filingtext.config import FilingTextConfig, load_config
from glint.filingtext.fetch import FetchedFiling, fetch_filing, filing_folder
from glint.filingtext.locate import FilingRef, latest_filing, read_submission_doc
from glint.filingtext.models import FilingText
from glint.filingtext.pipeline import SourceDocument, extract_filing, extractor_version
from glint.ingest.sec.download import latest_folder
from glint.universe.tickers import build_ticker_map, canonical_symbol, ticker_index


class FilingTextError(GlintError):
    """A filing can't be found or read; the message says what to do."""

    code = "FILING_TEXT_ERROR"


@dataclass(frozen=True)
class Company:
    cik: str
    name: str
    ticker: str


def _bulk_folder(paths: Paths) -> Path:
    folder = latest_folder(paths.sec_raw)
    if folder is None:
        raise FilingTextError(f"no SEC bulk download in {paths.sec_raw}: run `glint ingest sec`")
    return folder


def resolve_company(ticker: str, paths: Paths) -> Company:
    folder = _bulk_folder(paths)
    doc = orjson.loads((folder / "company_tickers_exchange.json").read_bytes())
    tmap = build_ticker_map(doc)
    symbol = canonical_symbol(ticker.strip().upper())
    cik = ticker_index(tmap).get(symbol)
    if cik is None:
        raise FilingTextError(f"{ticker}: not in SEC's ticker list ({folder.name})")
    return Company(cik=cik, name=tmap[cik].sec_name, ticker=symbol)


def find_filing(
    company: Company,
    paths: Paths,
    forms: tuple[str, ...],
    accession: str | None = None,
) -> FilingRef:
    folder = _bulk_folder(paths)
    sub = read_submission_doc(folder / "submissions.zip", company.cik)
    if sub is None:
        raise FilingTextError(f"{company.ticker}: no submissions for CIK {company.cik}")
    filing = latest_filing(sub, forms, accession)
    if filing is None:
        wanted = accession or " or ".join(forms)
        raise FilingTextError(f"{company.ticker}: no {wanted} in the submissions index")
    return filing


def cache_path(folder: Path, cfg: FilingTextConfig) -> Path:
    return folder / f"extract-{extractor_version(cfg)}.json"


def extract_folder(
    fetched: FetchedFiling, cfg: FilingTextConfig, company_name: str | None = None
) -> FilingText:
    """Extract from documents already in a filing folder (no network), using the cache."""
    path = cache_path(fetched.folder, cfg)
    if path.exists():
        return FilingText.model_validate_json(path.read_bytes())
    sources = [
        SourceDocument(d.name, d.type, (fetched.folder / d.name).read_bytes())
        for d in fetched.documents
    ]
    result = extract_filing(fetched.filing, sources, cfg, company_name)
    tmp = path.with_name(path.name + ".part")
    tmp.write_text(result.model_dump_json(indent=2))
    tmp.replace(path)
    return result


def document_text(folder: Path, name: str) -> str:
    """The plain text a document's offsets index (the extractor version in use)."""
    return html_to_doctext((folder / name).read_bytes()).text


async def read_filing_text(
    ticker: str,
    *,
    paths: Paths,
    gateway: SecGateway,
    quarterly: bool = False,
    accession: str | None = None,
    cfg: FilingTextConfig | None = None,
) -> tuple[Company, FilingText, Path]:
    """The latest annual report (or 10-Q, or the named filing) of `ticker`, extracted."""
    cfg = cfg or load_config()
    company = resolve_company(ticker, paths)
    forms = cfg.forms.quarterly if quarterly else cfg.forms.annual
    filing = find_filing(company, paths, forms, accession)
    folder = filing_folder(paths.raw_dir, filing)
    fetched = await fetch_filing(gateway, paths.raw_dir, filing)
    return company, extract_folder(fetched, cfg, company.name), folder
