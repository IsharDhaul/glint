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
from typing import Any, Literal

import duckdb
import pytest

from glint.agents import inputs as ins
from glint.agents import triggers as tr
from glint.agents.debate import Room, decide, start_and_run
from glint.agents.roles import request_role, review_answer, room_answer, room_no_action
from glint.contracts.config import load_valuation
from glint.contracts.enums import (
    AgentRole,
    DebateStatus,
    DecisionOutcome,
    LedgerEventType,
    LlmMode,
)
from glint.contracts.fund import LedgerEvent
from glint.contracts.metrics import load_registry
from glint.contracts.room import ProposalRequest
from glint.evidence.models import EvidenceItem, EvidenceKind, GuidanceLabel, ModelChoice
from glint.fund import engine, ledger
from glint.fund import store as funds
from glint.fund.clock import ReplayClock
from glint.fund.prices import PriceBook, Series
from glint.llm.batch import BatchRun
from glint.llm.client import Gateway
from glint.llm.config import GatewayConfig
from glint.llm.ladder import Work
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


# --- Holding reviews (WT-66) ---------------------------------------------------------------------


@dataclass
class PlantedEvidence:
    """An evidence source that returns what a test planted (WT-65's item shape), and counts how
    often it was asked for text, which is what costs money in the real one."""

    planted: list[EvidenceItem] = field(default_factory=list[EvidenceItem])
    notes: tuple[str, ...] = ()
    incomplete: frozenset[str] = frozenset()  # accessions whose text "couldn't be read" yet
    items_calls: int = 0
    works: list[Work] = field(default_factory=list[Work])  # the Work each `items` call carried

    def filings(self, ticker: str, since: date) -> list[tr.Filing]:
        return [
            tr.Filing(i.id, i.form, tuple(i.items), i.available_from)
            for i in self.planted
            if i.kind is EvidenceKind.FILING and i.filing_date >= since
        ]

    def items(
        self,
        ticker: str,
        since: date,
        *,
        run_id: str | None,
        work: Work = Work.REQUESTED,
        labels: BatchRun | None = None,
    ) -> ins.Evidence:
        self.items_calls += 1
        self.works.append(work)
        found = tuple(i for i in self.planted if i.filing_date >= since)
        return ins.Evidence(found, self.notes, self.incomplete)


def filing_item(accession: str, available: date, form: str = "8-K") -> EvidenceItem:
    """A bare filing, as WT-65 lists it. Fiction about a synthetic company (principle 13)."""
    return EvidenceItem(
        id=f"filing:{accession}",
        kind=EvidenceKind.FILING,
        accession=accession,
        form=form,
        items=["2.02", "9.01"] if form == "8-K" else [],
        accepted_at=None,
        filing_date=available,
        available_from=available,
        availability="planted by a test",
        url=f"https://example.invalid/{accession}",
        document=None,
        start=None,
        end=None,
        text=None,
    )


def text_item(
    accession: str,
    available: date,
    text: str,
    *,
    kind: EvidenceKind = EvidenceKind.GUIDANCE,
    start: int = 100,
    label: GuidanceLabel | None = None,
) -> EvidenceItem:
    """Verbatim text from a planted filing. `label`: a model's label on it, which a review must
    never be shown."""
    return EvidenceItem(
        id=f"{kind.value}:{accession}:ex99.htm:{start}-{start + len(text)}",
        kind=kind,
        accession=accession,
        form="8-K",
        items=["2.02", "9.01"],
        accepted_at=None,
        filing_date=available,
        available_from=available,
        availability="planted by a test",
        url=f"https://example.invalid/{accession}/ex99.htm",
        document="ex99.htm",
        start=start,
        end=start + len(text),
        text=text,
        label=None
        if label is None
        else ModelChoice(value=label, model="claude-haiku-5-5", prompt_version="1+rules.2"),
    )


@dataclass
class Held:
    """A fund that holds the suite company: decided at `decided` by a planted debate and filled
    at the next close. `go` moves the clock, and the fund with it."""

    s: Setup
    debate_id: str
    decided: date
    filled: date
    evidence: PlantedEvidence

    @property
    def room(self) -> Room:
        return self.s.room

    def session(self, after_fill: int) -> date:
        cal = self.s.sessions
        return cal[cal.index(self.filled) + after_fill]

    def go(self, after_fill: int) -> date:
        """Move the clock to `after_fill` sessions after the fill and process the fund to it."""
        day = self.session(after_fill)
        self.s.clock.set(day)
        with closing(self.room.connect()) as con:
            engine.advance(con, self.room.owner_id, self.s.fund_id, self.room.prices, day)
        return day

    def events(self, *types: LedgerEventType) -> list[LedgerEvent]:
        with closing(self.room.connect()) as con:
            return ledger.events(con, self.room.owner_id, self.s.fund_id, types=types or None)

    def weight(self) -> float:
        with closing(self.room.connect()) as con:
            fund = funds.get(con, self.room.owner_id, self.s.fund_id)
            state = ins.fund_state(
                con, self.room.owner_id, fund, self.room.prices,
                session=self.s.clock.session(), ticker=self.s.ticker,
            )  # fmt: skip
        return state.weight(self.s.ticker)


HELD_SESSIONS_BEFORE_END = 40
"""The holding is decided this many sessions before the build's last, so a review has room to
come a week later, and a price move has 60 sessions of returns before it."""


def hold_suite_company(
    s: Setup, *, size: float = 0.06, analyst: dict[str, Any] | None = None
) -> Held:
    """Decide and fill a position in the suite company on planted answers: the analyst asks for
    `size`, risk accepts it, the PM approves, and the person approves."""
    c = claim(s)
    s.transport.say(AgentRole.ANALYST, analyst_answer(s.ticker, c, size=size, **(analyst or {})))
    s.transport.say(AgentRole.RISK, risk_answer(size))
    s.transport.say(AgentRole.PM, pm_answer("approve", size))
    rec = start_and_run(s.room, ProposalRequest(ticker=s.ticker))
    assert rec.status is DebateStatus.AWAITING_DECISION, rec.status
    decide(s.room, rec.proposal.id, DecisionOutcome.APPROVE)
    decided = s.clock.session()
    filled = s.sessions[s.sessions.index(decided) + 1]
    evidence = PlantedEvidence()
    s.room.evidence = evidence
    held = Held(s, rec.proposal.id, decided, filled, evidence)
    held.go(0)
    assert held.weight() > 0
    s.transport.sent.clear()
    return held


@pytest.fixture
def held(
    tmp_path: Path,
    suite_build: tuple[Path, str, str],
    cur: duckdb.DuckDBPyConnection,
    prices: PriceBook,
    user_db: UserDatabase,
) -> Held:
    """A fund holding about 6% in the suite company since 40 sessions before the build's end,
    with the clock at the fill session and nothing planted yet."""
    _, cik, ticker = suite_build
    session = prices.calendar[-HELD_SESSIONS_BEFORE_END]
    fund_id = open_fund_at(user_db, prices, session)
    report_id = plain_report(cur, cik, user_db)
    transport = ScriptedTransport()
    gateway = Gateway(gateway_config(tmp_path), transport, user_db, clock=lambda: NOW)
    clock = ReplayClock(prices.calendar, session)
    known = {t for (t,) in cur.execute("SELECT unnest(tickers) FROM companies").fetchall()}
    room = Room(user_db=user_db, prices=prices, gateway=gateway, clock=clock,
                tickers=lambda t: t in known)  # fmt: skip
    return hold_suite_company(Setup(room, transport, fund_id, report_id, ticker, cik, clock))


def with_closes(prices: PriceBook, ticker: str, closes: dict[date, float]) -> PriceBook:
    """`prices` with `ticker`'s close replaced on the given sessions (to plant a move). Every
    other name reads through to the build."""
    s = prices.series(ticker)
    changed = Series(
        dates=s.dates,
        closes=tuple(closes.get(d, c) for d, c in zip(s.dates, s.closes, strict=True)),
        volumes=s.volumes,
        splits=s.splits,
    )
    return PriceBook(
        build_id=prices.build_id,
        benchmark=prices.benchmark,
        calendar=prices.calendar,
        loader=lambda t: changed if t == ticker else prices.series(t),
        companies=prices.company,
    )


def flat_from(prices: PriceBook, ticker: str, start: date, close: float) -> dict[date, float]:
    """Closes that hold `ticker` at `close` from `start` on: a quiet tape to plant a case on."""
    return {d: close for d in prices.series(ticker).dates if d >= start}


NOT_TOLD: dict[str, Any] = {"criterion": "K2", "status": "cannot_tell", "shown_by": []}
"""The held position's second kill criterion is a filing condition (`analyst_answer`), so every
review answer must check it; its first is its stop-loss, which code checks."""


def hold_answer(ticker: str, **changes: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "criteria": [NOT_TOLD],
        "ticker": ticker,
        "whats_new": "Nothing in the digest or the filings is new since the last look.",
        "explanation": "The figures the position rests on are where they were.",
        "reason": "NO_NEW_EVIDENCE",
        "cited_claims": [],
        "cited_evidence": [],
        "p_thesis": 0.6,
        "key_unknowns": [],
    }
    return {**base, **changes}


def trade_answer(
    ticker: str, claim_key: str, action: str, size: float, **changes: Any
) -> dict[str, Any]:
    """A review's trade: a proposal's fields, the kill-criteria check and the evidence cited."""
    base = analyst_answer(ticker, claim_key, action=action, size=size)
    return {"criteria": [NOT_TOLD], **base, "cited_evidence": [], **changes}


def say_review(
    transport: ScriptedTransport, kind: Literal["hold", "trade"], answer: dict[str, Any] | str
) -> None:
    """Plant the analyst's review answer, in the review's own format (`hold` or `trade`); a
    string is sent as written."""
    text = answer if isinstance(answer, str) else json.dumps(review_answer(kind, answer))
    transport.answers.setdefault(AgentRole.ANALYST, []).append(text)
