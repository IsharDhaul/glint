"""Ticker to stored report (WT-29): build, filing text, digest, claims, narrative, store.

    report = generate_report("ADBE", no_llm=False)      # the CLI and the API's job both call this

`make_report` is the core with everything injected (a build cursor, the filing text already read,
a gateway or none), so tests run it on a synthetic build with replayed answers. `generate_report`
opens the current build, reads the filing text (through `core/http.py` when it isn't cached) and
opens the gateway for `GLINT_LLM_MODE`.

Cost per report is logged (`research_report_cost`) and stored in `narrative_json`.
"""

import asyncio
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime

import duckdb

from glint.api.build import build_db_path, connect_read_only, read_pointer
from glint.api.search import SearchIndex
from glint.contracts.config import ValuationConfig, load_valuation
from glint.contracts.metrics import MetricRegistry
from glint.contracts.research import ResearchReport
from glint.core.errors import GlintError
from glint.core.http import SecGateway
from glint.core.log import get_logger, log_event
from glint.core.paths import Paths
from glint.core.settings import Settings, get_settings
from glint.filingtext.models import FilingText
from glint.filingtext.service import read_filing_text
from glint.llm.client import Gateway
from glint.llm.gateway import open_gateway
from glint.llm.grounding import TickerResolver
from glint.research.claims import claims_from_digest
from glint.research.digest import Digest, build_digest
from glint.research.narrative import Narrative, plain_narrative, write_narrative
from glint.research.read import read_digest_inputs
from glint.research.report import assemble, narrative_record
from glint.research.store import save_report
from glint.screen.engine import registry_for_build
from glint.user.db import UserDatabase, new_id

log = get_logger("glint.research")


class ResearchError(GlintError):
    """A report can't be made: no build, or an unknown ticker. The message says what to do."""

    code = "RESEARCH_ERROR"


@dataclass(frozen=True)
class Made:
    report: ResearchReport
    digest: Digest
    narrative: Narrative


def make_report(
    cur: duckdb.DuckDBPyConnection,
    cik: str,
    *,
    registry: MetricRegistry,
    build_id: str,
    valuation: ValuationConfig,
    filing: FilingText | None,
    filing_null_reason: str | None,
    user_db: UserDatabase,
    gateway: Gateway | None,
    tickers: TickerResolver | None,
    no_llm: bool = False,
    clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    make_id: Callable[[], str] = new_id,
) -> Made:
    """One report for one company on one build, stored as a new immutable version."""
    digest = build_digest(
        read_digest_inputs(
            cur,
            cik,
            registry=registry,
            build_id=build_id,
            valuation=valuation,
            filing=filing,
            filing_null_reason=filing_null_reason,
        )
    )
    claims = claims_from_digest(digest, make_id)
    report_id = make_id()
    if no_llm:
        narrative = plain_narrative("no_llm")
    else:
        assert gateway is not None, "a narrative needs a gateway (or no_llm=True)"
        narrative = write_narrative(
            gateway, digest, run_id=report_id, report_id=report_id, tickers=tickers
        )
    report = assemble(
        report_id=report_id,
        digest=digest,
        claims=claims,
        narrative=narrative,
        created_at=clock(),
    )
    owner = user_db.ensure()
    con = user_db.connect()
    try:
        save_report(con, owner.id, report, digest, narrative_record(narrative))
    finally:
        con.close()
    log_event(
        log,
        "research_report_cost",
        report=report.id,
        ticker=report.ticker,
        mode=report.mode.value,
        cost_usd=round(narrative.cost_usd, 6),
        calls=sum(1 for s in narrative.sections if s.call_id),
        build=build_id,
    )
    return Made(report, digest, narrative)


def read_filing(ticker: str, paths: Paths) -> tuple[FilingText | None, str | None]:
    """The latest annual report's text, or why there isn't any (never a reason to stop)."""

    async def run() -> FilingText:
        _, ft, _ = await read_filing_text(ticker, paths=paths, gateway=SecGateway)
        return ft

    try:
        return asyncio.run(run()), None
    except GlintError as exc:
        return None, f"filing text unavailable: {exc.message}"
    except Exception as exc:  # a network or parse failure must not stop a report
        return None, f"filing text unavailable: {type(exc).__name__}: {exc}"


FilingFn = Callable[[str, Paths], tuple[FilingText | None, str | None]]


def report_on_build(
    con: duckdb.DuckDBPyConnection,
    ticker: str,
    *,
    build_id: str,
    synthetic: bool,
    index: SearchIndex,
    paths: Paths,
    user_db: UserDatabase,
    gateway: Gateway | None,
    no_llm: bool,
    filing: FilingFn = read_filing,
    clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    make_id: Callable[[], str] = new_id,
) -> Made:
    """A report for `ticker` on an open build (the CLI's, the API job's and the mocks' path)."""
    found = index.lookup(ticker.strip().upper())
    if found is None:
        raise ResearchError(f"no company with ticker {ticker!r} in this build")
    entry, symbol = found
    if synthetic:
        ft, ft_reason = None, "synthetic build: no filing text"
    else:
        ft, ft_reason = filing(symbol, paths)
    return make_report(
        con,
        entry.cik,
        registry=registry_for_build(con),
        build_id=build_id,
        valuation=load_valuation(),
        filing=ft,
        filing_null_reason=ft_reason,
        user_db=user_db,
        gateway=gateway,
        tickers=lambda t: index.lookup(t) is not None,
        no_llm=no_llm,
        clock=clock,
        make_id=make_id,
    )


def generate_report(
    ticker: str,
    *,
    settings: Settings | None = None,
    no_llm: bool = False,
    gateway: Gateway | None = None,
    filing: FilingFn = read_filing,
) -> Made:
    """A report on the current build, stored in the user database."""
    s = settings or get_settings()
    paths = Paths.from_settings(s)
    pointer = read_pointer(paths)
    if pointer is None:
        raise ResearchError("no build yet: run `glint refresh` (or `glint fixtures synthetic`)")
    con = connect_read_only(build_db_path(pointer, paths))
    try:
        user_db = UserDatabase(paths.user_db)
        if not no_llm and gateway is None:
            gateway = open_gateway(s, user_db=user_db)
        return report_on_build(
            con,
            ticker,
            build_id=pointer.build_id,
            synthetic=pointer.synthetic,
            index=SearchIndex.from_connection(con),
            paths=paths,
            user_db=user_db,
            gateway=gateway,
            no_llm=no_llm,
            filing=filing,
        )
    finally:
        con.close()
