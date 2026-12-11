"""The first live debate as a recording suite (WT-54): `glint llm record glint.agents.live:run`.

The first live debate (ADBE, opened 2026-12-07 on build 20261205T221429Z; docs/decisions/WT-54.md)
wasn't recorded. A live run stores each turn's checked answer, not the model's raw text, so that
debate can't be replayed as it ran. This suite rebuilds the world it read and holds the debate
again under the current prompt, recorded once (about $0.15), so tests replay a debate on a real
company. The world is frozen in `tests/fixtures/llm/agents_live_world.json`, which `freeze` wrote
from the real data, read-only:

- the research report the debate read (plain, no narrative), as stored: report, digest, narrative;
- the fund on its first day: inception, starting capital, cash only, no earlier decisions;
- the company's and the benchmark's daily bars for the last `SESSIONS` sessions to the debate's
  session: enough for the liquidity limit's 63-session average and for the calendar;
- the tickers a check could meet: every all-caps token in the report or the live turns that the
  build knows (the live room asked the whole search index; a token outside this list is refused);
- the inputs the live debate's first turn stored. The replay test compares them with what this
  suite sends: if they differ, this is no longer that debate's world.

The data is real and trimmed: filings (tier 1) and prices (tier 2) as the build had them. The
answers are new. They answer the current prompt, not the one whose answers Ishar decided on;
that debate's own record stays in `data/user.sqlite`.

**Recorded with the abstention rule off (WT-64).** `run` holds the debate with
`abstain.min_p_thesis` at zero, so the recordings carry every turn the agents would take on their
own, through to the PM. The threshold is never in a request, so the same recordings replay under
the configured threshold too (`debate`, the default). Since 2026-12-11 the threshold is compared
with the first proposal only, and this one's `p_thesis` (0.55) is not below 0.55, so under the
configured threshold the debate also reaches the PM; until then the revision (0.52) ended it.

**Where rows go.** As `glint.agents.suite`: a throwaway database, never `data/user.sqlite`
(principle 9); the gateway's call rows are copied back so the month's spend counts.
"""

import json
import re
import sqlite3
import tempfile
from collections.abc import Generator, Iterator
from contextlib import closing, contextmanager
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any, cast

import duckdb
import orjson

from glint.agents import suite
from glint.agents.debate import Room, open_debate, run_debate
from glint.agents.store import DebateRecord
from glint.contracts.config import AbstainConfig
from glint.contracts.enums import Direction, Sector, TradeAction
from glint.contracts.research import ResearchReport
from glint.contracts.room import ProposalRequest
from glint.fund import engine
from glint.fund.clock import ReplayClock
from glint.fund.ledger import WALL, Recorder
from glint.fund.prices import CompanyRef, PriceBook, Series, Split
from glint.llm.client import Completion, Gateway
from glint.llm.gateway import recordings_dir
from glint.research.digest import Digest
from glint.research.report import StoredNarrative
from glint.research.store import get_digest, get_narrative, get_report, save_report
from glint.user.db import UserDatabase

SUITE = "agents_live_run"  # the recordings folder `resolve_suite` names for this module
WORLD_FILE = recordings_dir(SUITE).parent / "agents_live_world.json"
SESSIONS = 130
"""Bars kept per ticker: the liquidity limit averages 63 sessions; the rest is margin. Plumbing."""
TICKER_TOKEN = re.compile(r"\b[A-Z]{2,5}(?:\.[A-Z])?\b")
FROZEN_AT = datetime(2026, 12, 7, 23, 0, tzinfo=UTC)


@dataclass(frozen=True)
class LiveWorld:
    """What the live debate read, as `freeze` wrote it."""

    proposal_id: str
    build_id: str
    session: date
    ticker: str
    action: TradeAction
    direction: Direction
    fund_name: str
    starting_capital: float
    report: ResearchReport
    digest: Digest
    narrative: StoredNarrative
    company: CompanyRef
    series: dict[str, Series]
    known_tickers: frozenset[str]
    first_turn_inputs: dict[str, Any]

    def prices(self) -> PriceBook:
        return PriceBook.from_series(self.build_id, self.series, {self.ticker: self.company})


def _series_json(s: Series) -> dict[str, Any]:
    return {
        "dates": [d.isoformat() for d in s.dates],
        "closes": list(s.closes),
        "volumes": list(s.volumes),
        "splits": [[x.execution_date.isoformat(), x.split_from, x.split_to] for x in s.splits],
    }


def _series(data: dict[str, Any]) -> Series:
    return Series(
        dates=tuple(date.fromisoformat(d) for d in data["dates"]),
        closes=tuple(float(c) for c in data["closes"]),
        volumes=tuple(None if v is None else float(v) for v in data["volumes"]),
        splits=tuple(
            Split(date.fromisoformat(d), float(f), float(t)) for d, f, t in data["splits"]
        ),
    )


def _trim(s: Series, through: date, sessions: int) -> Series:
    keep = [i for i, d in enumerate(s.dates) if d <= through][-sessions:]
    first = s.dates[keep[0]]
    return Series(
        dates=tuple(s.dates[i] for i in keep),
        closes=tuple(s.closes[i] for i in keep),
        volumes=tuple(s.volumes[i] for i in keep),
        splits=tuple(x for x in s.splits if first < x.execution_date <= through),
    )


def load_world(path: Path = WORLD_FILE) -> LiveWorld:
    data = json.loads(path.read_text())
    company = data["company"]
    return LiveWorld(
        proposal_id=data["proposal_id"],
        build_id=data["build_id"],
        session=date.fromisoformat(data["session"]),
        ticker=data["ticker"],
        action=TradeAction(data["action"]),
        direction=Direction(data["direction"]),
        fund_name=data["fund"]["name"],
        starting_capital=float(data["fund"]["starting_capital"]),
        report=ResearchReport.model_validate(data["report"]),
        digest=Digest.model_validate(data["digest"]),
        narrative=StoredNarrative.model_validate(data["narrative"]),
        company=CompanyRef(
            company["cik"], None if company["sector"] is None else Sector(company["sector"])
        ),
        series={t: _series(s) for t, s in data["series"].items()},
        known_tickers=frozenset(data["known_tickers"]),
        first_turn_inputs=data["first_turn_inputs"],
    )


@contextmanager
def live_world(
    gateway: Gateway, folder: Path, *, world: LiveWorld | None = None, rec: Recorder = WALL
) -> Generator[tuple[LiveWorld, Room]]:
    """The live debate's world in `folder`: its report and day-one fund in a throwaway database,
    a room on the frozen bars at the debate's session. `gateway` answers (metering moves here)."""
    w = world or load_world()
    prices = w.prices()
    if prices.latest != w.session:
        raise ValueError(f"the frozen calendar ends {prices.latest}, not at {w.session}")
    user_db = UserDatabase(folder / "user.sqlite")
    owner = user_db.ensure().id
    with closing(user_db.connect()) as con:
        save_report(con, owner, w.report, w.digest, w.narrative)
        engine.open_fund(con, owner, prices, capital=w.starting_capital, name=w.fund_name, rec=rec)
    room = Room(
        user_db=user_db,
        prices=prices,
        gateway=suite._local_gateway(gateway, user_db),  # pyright: ignore[reportPrivateUsage]
        clock=ReplayClock(prices.calendar, w.session),
        tickers=lambda t: t in w.known_tickers,
        rec=rec,
    )
    yield w, room


RULE_OFF = AbstainConfig(min_p_thesis=0.0)
"""No probability is below zero: code never forces no action. For recording, and for tests that
replay the whole debate; the fund itself always runs on config/agents.yaml."""


def debate(world: LiveWorld, room: Room, run_id: str, *, abstain: bool = True) -> DebateRecord:
    """The debate on the frozen world. `abstain=False`: with the abstention rule off (`RULE_OFF`),
    so every recorded turn is replayed."""
    room.run_id = run_id
    if not abstain:
        room.config = room.config.model_copy(update={"abstain": RULE_OFF})
    request = ProposalRequest(
        ticker=world.ticker, action=world.action, direction=world.direction,
        report_id=world.report.id,
    )  # fmt: skip
    opened = open_debate(room, request)
    return run_debate(room, opened.proposal.id)


def run(gateway: Gateway, run_id: str) -> list[Completion[Any]]:
    """The live debate again, on its frozen world, with the abstention rule off: every turn the
    replay tests send, under either threshold."""
    completions: list[Completion[Any]] = []
    with tempfile.TemporaryDirectory() as tmp, live_world(gateway, Path(tmp)) as (world, room):
        room.on_completion = completions.append
        debate(world, room, run_id, abstain=False)
        suite.copy_calls(room.user_db, gateway.user_db)
    return completions


# --- Freezing it (once, from the real data; never in tests) ---------------------------------------


def _rows(con: sqlite3.Connection, sql: str, args: list[object]) -> Iterator[sqlite3.Row]:
    yield from con.execute(sql, args).fetchall()


def freeze(user_sqlite: Path, build: Path, proposal_id: str, out: Path = WORLD_FILE) -> Path:
    """Write a stored debate's world to `out`, reading `user_sqlite` and the build read-only."""
    con = sqlite3.connect(f"file:{user_sqlite}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    cur = duckdb.connect(str(build), read_only=True)
    try:
        p = con.execute("SELECT * FROM proposals WHERE id = ?", [proposal_id]).fetchone()
        if p is None:
            raise ValueError(f"no proposal {proposal_id} in {user_sqlite}")
        owner, report_id = str(p["owner_id"]), str(p["report_id"])
        f = con.execute("SELECT * FROM funds WHERE id = ?", [p["fund_id"]]).fetchone()
        assert f is not None
        turns = list(_rows(con,
            "SELECT inputs_json, output_json FROM agent_turns WHERE proposal_id = ?"
            " ORDER BY turn_order", [proposal_id]))  # fmt: skip
        first = json.loads(turns[0]["inputs_json"])
        report = get_report(con, owner, report_id)
        digest = get_digest(con, owner, report_id)
        narrative = get_narrative(con, owner, report_id)
        assert report is not None and digest is not None and narrative is not None
        prices = PriceBook.from_build(cur, report.build_id)
        session = date.fromisoformat(first["session"])
        ticker = str(p["ticker"])
        company = prices.company(ticker)
        text = digest.model_dump_json() + "".join(str(t["output_json"] or "") for t in turns)
        known = sorted(
            t for t in set(TICKER_TOKEN.findall(text)) | {ticker, prices.benchmark}
            if prices.company(t).cik is not None or t == prices.benchmark
        )  # fmt: skip
        world: dict[str, Any] = {
            "note": (
                "The world of the first live debate (WT-54), frozen from data/user.sqlite and its"
                " build, read-only. Real filings and prices, trimmed. See glint/agents/live.py."
            ),
            "frozen_at": FROZEN_AT.isoformat(),
            "proposal_id": proposal_id,
            "build_id": report.build_id,
            "session": session.isoformat(),
            "ticker": ticker,
            "action": p["action"],
            "direction": p["direction"],
            "fund": {
                "name": f["name"],
                "inception": f["inception"],
                "starting_capital": f["starting_capital"],
            },
            "report": report.model_dump(mode="json"),
            "digest": digest.model_dump(mode="json"),
            "narrative": narrative.model_dump(mode="json"),
            "company": {
                "cik": company.cik,
                "sector": None if company.sector is None else company.sector.value,
            },
            "series": {
                t: _series_json(_trim(prices.series(t), session, SESSIONS))
                for t in (ticker, prices.benchmark)
            },
            "known_tickers": known,
            "first_turn_inputs": cast("dict[str, Any]", first["inputs"]),
        }
    finally:
        cur.close()
        con.close()
    out.write_bytes(orjson.dumps(world, option=orjson.OPT_INDENT_2 | orjson.OPT_SORT_KEYS) + b"\n")
    return out
