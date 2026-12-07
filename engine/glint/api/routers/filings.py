"""`GET /api/filings/{ticker}/text` (WT-45): the latest annual report as sections and excerpts.

Read-only and offline: it serves the extraction of documents already in `raw/sec-text`
(`glint text TICKER` fetches a filing once; so does a research report). With nothing on disk the
answer is `filing: null` with a reason and what to run, never an error and never a fetch. A
synthetic build has no filings at all.
"""

from collections.abc import Callable

from fastapi import APIRouter, Request

from glint.api.build import Build
from glint.api.deps import CurrentBuild, response_build_id
from glint.api.errors import ApiError
from glint.api.search import SearchIndex
from glint.contracts.api import ErrorCode
from glint.contracts.filing import FilingTextResponse
from glint.core.paths import Paths
from glint.filingtext.service import cached_filing_text

router = APIRouter(tags=["filings"])

paths: Callable[[], Paths] = Paths.from_settings  # tests point it at a folder of fixtures


def _symbol(build: Build, ticker: str) -> str:
    found = build.cached("search", lambda b: SearchIndex.from_connection(b.cursor())).lookup(
        ticker.strip().upper()
    )
    if found is None:
        raise ApiError(404, ErrorCode.UNKNOWN_TICKER, f"No company with ticker {ticker!r}")
    return found[1]


@router.get("/api/filings/{ticker}/text")
def filing_text(request: Request, ticker: str, build: CurrentBuild) -> FilingTextResponse:
    symbol = _symbol(build, ticker)
    build_id = response_build_id(request)
    if build.synthetic:
        return FilingTextResponse(
            build_id=build_id, ticker=symbol, filing=None, null_reason="synthetic_build",
            message="Synthetic companies have no filings.",
        )  # fmt: skip
    filing, fetched, message = cached_filing_text(symbol, paths())
    reason = None if filing is not None else ("unavailable" if fetched else "not_fetched")
    return FilingTextResponse(
        build_id=build_id, ticker=symbol, filing=filing, null_reason=reason, message=message
    )
