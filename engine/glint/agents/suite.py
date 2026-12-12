"""The agent-room recording suite: `glint llm record glint.agents.suite:run` (about $0.20).

Two debates on the research suite's synthetic build (seed 7, WT-29), so every request is
byte-identical between recording and replay:

- the suite company's plain report (no narrative: the agents read the digest);
- a paper fund started at the third-to-last session that buys `HOLDING_SHARES` of another
  synthetic company, filled at the next close, so the book has a holding (and a correlation);
- the debate at the second-to-last session. `tests/agents/test_suite_replay.py` replays it, then
  decides, and the order fills at the last session's close;
- a second debate (WT-64) at the same session on `THIN`, a synthetic foreign filer whose digest
  has no market cap and no valuation multiple, with a plain report of its own. Nothing is decided
  in the first debate before it, so its requests don't depend on the first one's answers.

Nothing here is real data: "Synthetic Co" names, SYN tickers, made-up accessions.

**Where rows go.** The fund, the report and the turns live in a throwaway database, never
`data/user.sqlite` (principle 9). The gateway's `llm_calls` rows are written there too (a turn's
row points at its call), then copied into the gateway's own database, so the month's spend still
counts. The throwaway gateway's monthly cap is what's left of the real month's budget, so a
recording can't spend past it.
"""

import math
import sqlite3
import tempfile
from collections.abc import Generator
from contextlib import closing, contextmanager
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import duckdb

from glint.agents.debate import Room, open_debate, run_debate
from glint.agents.store import DebateRecord
from glint.contracts.config import load_valuation
from glint.contracts.enums import OrderSide
from glint.contracts.fund import OrderRequest
from glint.contracts.metrics import load_registry
from glint.contracts.room import ProposalRequest
from glint.fund import engine
from glint.fund import store as funds
from glint.fund.broker import PaperBroker
from glint.fund.clock import ReplayClock
from glint.fund.ledger import WALL, Recorder
from glint.fund.prices import PriceBook
from glint.llm.budget import month_to_date
from glint.llm.client import Completion, Gateway
from glint.research.service import make_report
from glint.research.suite import BUILD_ID, NO_FILING, synthetic_tickers, write_suite_build
from glint.user.db import UserDatabase

SUITE = "agents_suite_run"  # the recordings folder `resolve_suite` names for this module
HOLDING_SHARES = 400.0
THIN = "SYN0051"
"""The second debate's company: a synthetic foreign filer. Its price basis isn't comparable, so
its digest has no market cap, no enterprise value and no valuation multiple (FOREIGN_PRICE_BASIS),
and no ROIC. It has bars and volume, so the mandate would allow a trade: whether to make one is
left to the analyst."""
REPORT_CLOCK = datetime(2026, 12, 5, 12, 0, tzinfo=UTC)


@dataclass
class SuiteWorld:
    """The suite's build, throwaway user database, fund and room, ready for one debate."""

    build: Path
    cur: duckdb.DuckDBPyConnection
    user_db: UserDatabase
    prices: PriceBook
    room: Room
    fund_id: str
    ticker: str
    holding: str

    @property
    def debate_session(self) -> date:
        return self.prices.calendar[-2]


def suite_holding(cur: duckdb.DuckDBPyConnection, cik: str) -> str:
    """Another synthetic company in the suite company's sector (else any other), with bars."""
    row = cur.execute(
        "SELECT o.primary_ticker FROM companies o, companies c"
        " WHERE c.cik = ? AND o.cik <> c.cik AND o.primary_ticker IS NOT NULL"
        "   AND o.primary_ticker IN (SELECT DISTINCT ticker FROM prices_daily)"
        " ORDER BY (o.sector = c.sector) DESC, o.cik LIMIT 1",
        [cik],
    ).fetchone()
    assert row is not None
    return str(row[0])


@contextmanager
def suite_world(
    gateway: Gateway,
    folder: Path,
    *,
    holding_weight: float | None = None,
    rec: Recorder = WALL,
    coherent_pair: bool = False,
) -> Generator[SuiteWorld]:
    """Build everything in `folder`; `gateway` answers the debate (its user db is replaced).
    `holding_weight`: buy the holding to about this weight instead of `HOLDING_SHARES` (evals).
    `rec`: where row ids and stamps come from; mock mode passes a deterministic one so the
    exported debate regenerates byte for byte. Ids and stamps aren't in any request, so the
    recordings replay under either. `coherent_pair`: the build adds SYNQ and SYNW
    (`glint.agents.coherent_suite`); off, it is the build this suite's recordings were made on."""
    path = folder / "suite.duckdb"
    cik = write_suite_build(path, coherent_pair=coherent_pair)
    cur = duckdb.connect(str(path), read_only=True)
    try:
        prices = PriceBook.from_build(cur, BUILD_ID)
        ticker_row = cur.execute(
            "SELECT primary_ticker FROM companies WHERE cik = ?", [cik]
        ).fetchone()
        assert ticker_row is not None
        ticker, holding = str(ticker_row[0]), suite_holding(cur, cik)
        user_db = UserDatabase(folder / "user.sqlite")
        owner = user_db.ensure().id
        make_report(
            cur, cik, registry=load_registry(treat_all_as_live=True), build_id=BUILD_ID,
            valuation=load_valuation(), filing=None, filing_null_reason=NO_FILING,
            user_db=user_db, gateway=None, tickers=None, no_llm=True,
            clock=lambda: REPORT_CLOCK, make_id=rec.new_id,
        )  # fmt: skip
        start, debate_at = prices.calendar[-3], prices.calendar[-2]
        with closing(user_db.connect()) as con:
            f = funds.start(con, owner, inception=start, rec=rec)
            engine.advance(con, owner, f.id, prices, start, rec=rec)
            shares = HOLDING_SHARES
            if holding_weight is not None:
                close = prices.close(holding, start)
                assert close is not None
                shares = float(math.floor(holding_weight * f.starting_capital / close))
            PaperBroker(con, owner, prices, ReplayClock(prices.calendar, start), rec).submit(
                OrderRequest(fund_id=f.id, ticker=holding, side=OrderSide.BUY,
                             quantity=shares)
            )  # fmt: skip
            engine.advance(con, owner, f.id, prices, debate_at, rec=rec)  # the holding fills
        known = synthetic_tickers(path)
        local = _local_gateway(gateway, user_db)
        room = Room(
            user_db=user_db,
            prices=prices,
            gateway=local,
            clock=ReplayClock(prices.calendar, debate_at),
            tickers=lambda t: t in known,
            rec=rec,
        )
        yield SuiteWorld(path, cur, user_db, prices, room, f.id, ticker, holding)
    finally:
        cur.close()


def _local_gateway(gateway: Gateway, user_db: UserDatabase) -> Gateway:
    """The same transport and settings, metering into `user_db`, capped at what's left of the
    real month's budget."""
    with closing(gateway.user_db.connect()) as con:
        spent = month_to_date(con, gateway.user_db.ensure().id, gateway.clock())
    left = max(0.0, gateway.cfg.monthly_budget_usd - spent)
    cfg = replace(gateway.cfg, monthly_budget_usd=left)
    return Gateway(cfg, gateway.transport, user_db, cache=None, clock=gateway.clock)


def copy_calls(source: UserDatabase, target: UserDatabase) -> int:
    """Copy `llm_calls` rows into the target database under its owner (metering, not data)."""
    owner = target.ensure().id
    with closing(source.connect()) as src, closing(target.connect()) as dst:
        cur = src.execute("SELECT * FROM llm_calls")
        cols = [d[0] for d in cur.description if d[0] != "owner_id"]
        rows = cur.fetchall()
        if not rows:
            return 0
        dst.execute("BEGIN IMMEDIATE")
        try:
            dst.executemany(
                f"INSERT OR IGNORE INTO llm_calls (owner_id, {', '.join(cols)})"
                f" VALUES (?, {', '.join('?' for _ in cols)})",
                [(owner, *(r[c] for c in cols)) for r in rows],
            )
            dst.execute("COMMIT")
        except sqlite3.Error:
            dst.execute("ROLLBACK")
            raise
    return len(rows)


def report_on(world: SuiteWorld, ticker: str) -> str:
    """A plain report on another company of the suite build, so it can be debated; its id."""
    row = world.cur.execute(
        "SELECT cik FROM companies WHERE primary_ticker = ?", [ticker]
    ).fetchone()
    if row is None:
        raise ValueError(f"no company {ticker!r} in the suite build")
    made = make_report(
        world.cur, str(row[0]), registry=load_registry(treat_all_as_live=True),
        build_id=BUILD_ID, valuation=load_valuation(), filing=None,
        filing_null_reason=NO_FILING, user_db=world.user_db, gateway=None, tickers=None,
        no_llm=True, clock=lambda: REPORT_CLOCK, make_id=world.room.rec.new_id,
    )  # fmt: skip
    return made.report.id


def debate(world: SuiteWorld, run_id: str, ticker: str | None = None) -> DebateRecord:
    """One debate: on the suite company, or on `ticker` (which needs `report_on` first)."""
    world.room.run_id = run_id
    opened = open_debate(world.room, ProposalRequest(ticker=ticker or world.ticker))
    return run_debate(world.room, opened.proposal.id)


def thin_debate(world: SuiteWorld, run_id: str) -> DebateRecord:
    """The second debate: on `THIN`, with its own plain report."""
    report_on(world, THIN)
    return debate(world, run_id, THIN)


def run(gateway: Gateway, run_id: str) -> list[Completion[Any]]:
    """The suite company's debate, then the thin company's (what the replay tests send)."""
    completions: list[Completion[Any]] = []
    with tempfile.TemporaryDirectory() as tmp, suite_world(gateway, Path(tmp)) as world:
        world.room.on_completion = completions.append
        debate(world, run_id)
        thin_debate(world, run_id)
        copy_calls(world.user_db, gateway.user_db)
    return completions
