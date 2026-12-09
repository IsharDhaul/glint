"""Agent-room fixtures: the research suite's synthetic build, a plain report, a paper fund, and a
scripted transport for planted answers. Never real data: "Synthetic Co" names, SYN tickers.

A *planted* answer is written by a test (a good turn, an over-limit size, an invented number) and
played by `ScriptedTransport` in order, per role. The end-to-end test in `test_suite_replay.py`
replays answers recorded live instead (`glint llm record glint.agents.suite:run`).
"""

import json
from collections.abc import Iterator
from contextlib import closing
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import duckdb
import pytest

from glint.agents import inputs as ins
from glint.agents.debate import Room
from glint.agents.roles import request_role, room_answer, room_no_action
from glint.contracts.config import load_valuation
from glint.contracts.enums import AgentRole, LlmMode
from glint.contracts.metrics import load_registry
from glint.fund import engine
from glint.fund import store as funds
from glint.fund.clock import ReplayClock
from glint.fund.prices import PriceBook
from glint.llm.client import Gateway
from glint.llm.config import GatewayConfig
from glint.llm.transport import RawResponse, Request, Usage
from glint.research.service import make_report
from glint.research.store import get_digest
from glint.research.suite import BUILD_ID, write_suite_build
from glint.user.db import UserDatabase
from tests.conftest import make_settings

NOW = datetime(2026, 12, 5, 12, 0, tzinfo=UTC)
USAGE = Usage(12_000, 600)


@pytest.fixture(scope="session")
def suite_build(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, str, str]:
    """(build path, the suite company's CIK, its ticker)."""
    path = tmp_path_factory.mktemp("agents") / "suite.duckdb"
    cik = write_suite_build(path)
    con = duckdb.connect(str(path), read_only=True)
    try:
        row = con.execute("SELECT primary_ticker FROM companies WHERE cik = ?", [cik]).fetchone()
    finally:
        con.close()
    assert row is not None
    return path, cik, str(row[0])


@pytest.fixture
def cur(suite_build: tuple[Path, str, str]) -> Iterator[duckdb.DuckDBPyConnection]:
    con = duckdb.connect(str(suite_build[0]), read_only=True)
    yield con
    con.close()


@pytest.fixture
def prices(cur: duckdb.DuckDBPyConnection) -> PriceBook:
    return PriceBook.from_build(cur, BUILD_ID)


@pytest.fixture
def user_db(tmp_path: Path) -> UserDatabase:
    db = UserDatabase(tmp_path / "data" / "user.sqlite")
    db.ensure()
    return db


def open_fund_at(user_db: UserDatabase, prices: PriceBook, session: date) -> str:
    """A fund started at `session` with that session processed: the next one is in the build."""
    owner = user_db.ensure().id
    con = user_db.connect()
    try:
        f = funds.start(con, owner, inception=session)
        engine.advance(con, owner, f.id, prices, session)
        return f.id
    finally:
        con.close()


def plain_report(
    cur: duckdb.DuckDBPyConnection, cik: str, user_db: UserDatabase, build_id: str = BUILD_ID
) -> str:
    made = make_report(
        cur, cik, registry=load_registry(treat_all_as_live=True), build_id=build_id,
        valuation=load_valuation(), filing=None, filing_null_reason="synthetic build: no filing text",
        user_db=user_db, gateway=None, tickers=None, no_llm=True, clock=lambda: NOW,
    )  # fmt: skip
    return made.report.id


def gateway_config(tmp_path: Path) -> GatewayConfig:
    s = make_settings(
        db_dir=tmp_path / "data",
        raw_dir=tmp_path / "raw",
        llm_cache_dir=tmp_path / "llm-cache",
        llm_mode=LlmMode.REPLAY.value,
    )
    return GatewayConfig.resolve(s)


@dataclass
class ScriptedTransport:
    """Plays planted answers per role, in order; keeps every request it was sent."""

    answers: dict[AgentRole, list[str]] = field(default_factory=dict[AgentRole, list[str]])
    sent: list[Request] = field(default_factory=list[Request])

    def say(self, role: AgentRole, *answers: dict[str, Any] | str) -> None:
        """A dict is the role's own answer, sent in the room's one format; a string is sent as
        written (to plant a malformed answer)."""
        self.answers.setdefault(role, []).extend(
            a if isinstance(a, str) else json.dumps(room_answer(role, a)) for a in answers
        )

    def say_no_action(self, *answers: dict[str, Any]) -> None:
        """The analyst's no action, sent under the room format's `no_action` key."""
        self.answers.setdefault(AgentRole.ANALYST, []).extend(
            json.dumps(room_no_action(a)) for a in answers
        )

    def send(self, request: Request) -> RawResponse:
        self.sent.append(request)
        role = request_role(request)
        assert role is not None, "a room request names its role in the inputs"
        queue = self.answers.get(role) or []
        if not queue:
            raise AssertionError(f"no planted answer left for {role.value}")
        return RawResponse(model=request["model"], text=queue.pop(0), stop_reason="end_turn",
                           usage=USAGE)  # fmt: skip

    def roles_sent(self) -> list[AgentRole]:
        roles = [request_role(r) for r in self.sent]
        return [r for r in roles if r is not None]


@dataclass
class Setup:
    room: Room
    transport: ScriptedTransport
    fund_id: str
    report_id: str
    ticker: str
    cik: str
    clock: ReplayClock

    @property
    def sessions(self) -> tuple[date, ...]:
        return self.room.prices.calendar


@pytest.fixture
def setup(
    tmp_path: Path,
    suite_build: tuple[Path, str, str],
    cur: duckdb.DuckDBPyConnection,
    prices: PriceBook,
    user_db: UserDatabase,
) -> Setup:
    """A fund at the build's second-to-last session, a plain report on the suite company, and a
    room whose gateway plays planted answers."""
    _, cik, ticker = suite_build
    session = prices.calendar[-2]
    fund_id = open_fund_at(user_db, prices, session)
    report_id = plain_report(cur, cik, user_db)
    transport = ScriptedTransport()
    gateway = Gateway(gateway_config(tmp_path), transport, user_db, clock=lambda: NOW)
    clock = ReplayClock(prices.calendar, session)
    known = {t for (t,) in cur.execute("SELECT unnest(tickers) FROM companies").fetchall()}
    room = Room(user_db=user_db, prices=prices, gateway=gateway, clock=clock,
                tickers=lambda t: t in known)  # fmt: skip
    return Setup(room, transport, fund_id, report_id, ticker, cik, clock)


def analyst_answer(ticker: str, claim: str, **changes: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "action": "buy",
        "ticker": ticker,
        "size": 0.30,
        "thesis": "Cash generation is steady and the balance sheet carries little debt.",
        "variant_view": "The market treats the margin as cyclical; the history says otherwise.",
        "cited_claims": [claim],
        "exit_triggers": [
            {"kind": "stop_loss", "threshold": -0.15},
            {"kind": "lag_spy", "threshold": -0.1},
        ],
        "review_horizon_days": 90,
        "conviction": 0.6,
        # The decision fields (WT-64). 0.62 is above `abstain.min_p_thesis`, so this proposes.
        "whats_new": "The latest period's revenue is above the year before.",
        "valuation": "The price asks for the growth the digest already shows.",
        "case_against": "The margin could turn out to be cyclical after all.",
        "p_thesis": 0.62,
        "upside": 0.3,
        "downside": -0.2,
        "kill_criteria": [
            {"exit_trigger": "stop_loss", "filing_condition": None},
            {"exit_trigger": None, "filing_condition": "Free cash flow turns negative."},
        ],
        "key_unknowns": [
            {
                "question": "Does the margin hold through a weaker year?",
                "resolved_by": "The next annual report.",
            }
        ],
    }
    return {**base, **changes}


def no_action_answer(ticker: str, claims: list[str], **changes: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "ticker": ticker,
        "whats_new": "Nothing in the digest is new since the last period.",
        "explanation": "The figures a thesis would rest on are missing from the digest.",
        "reason": "MISSING_DATA",
        "cited_claims": claims,
        "p_thesis": None,
        "key_unknowns": [
            {
                "question": "What does the business earn on its capital?",
                "resolved_by": "A filing that reports operating income.",
            }
        ],
    }
    return {**base, **changes}


def sent_inputs(request: Request) -> dict[str, Any]:
    """The inputs a request carried, parsed back from its `<inputs>` block."""
    text = str(request["messages"][0]["content"][-1]["text"])
    body = text.removeprefix("<inputs>\n").removesuffix("\n</inputs>")
    parsed: dict[str, Any] = json.loads(body)
    return parsed


def risk_answer(max_size: float, **changes: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "concerns": ["The position would be the fund's largest."],
        "max_size": max_size,
        "reasons": "A smaller first position leaves room to add if the thesis holds.",
    }
    return {**base, **changes}


def pm_answer(outcome: str, size: float, **changes: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "outcome": outcome,
        "size": size,
        "exit_triggers": [{"kind": "stop_loss", "threshold": -0.15}],
        "reasons": "Risk's size is the better balance of conviction and concentration.",
    }
    return {**base, **changes}


def claim(s: Setup) -> str:
    with closing(s.room.connect()) as con:
        digest = get_digest(con, s.room.owner_id, s.report_id)
    assert digest is not None
    keys = ins.claims_view(digest)
    return "metric.roic" if "metric.roic" in keys else next(iter(keys))


def happy(s: Setup) -> None:
    c = claim(s)
    s.transport.say(AgentRole.ANALYST, analyst_answer(s.ticker, c, size=0.30))
    s.transport.say(AgentRole.RISK, risk_answer(0.06))
    s.transport.say(AgentRole.ANALYST, analyst_answer(s.ticker, c, size=0.06, conviction=0.5))
    s.transport.say(AgentRole.PM, pm_answer("approve", 0.06))
