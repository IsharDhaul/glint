"""`glint fund run` (WT-33 step 6): one agent-room run over the fund's saved screens.

1. Bring the fund up to the clock's session (`fund.engine.advance`): orders from earlier
   decisions fill first, so the book the agents read is current.
2. Candidates: every saved screen run on the current build, results in each screen's rank
   order, screens in the order they were saved; each company once.
3. Skip a company that already has a debate this session, or that has no research report on the
   current build (the agents read the report's digest; they never make one).
4. Debate each candidate until the day's quota is met (`max_proposals_per_day`, counting
   PROPOSAL events at this session) or the run's model budget is spent (D22). Every debate in a
   run shares one run id, so the gateway's per-run cap covers the whole run.

Without a reachable model (no key) the run proposes nothing and says why: a debate with no
model would only be withheld turns.
"""

import sqlite3
from contextlib import closing
from dataclasses import dataclass, field
from datetime import date

import duckdb
from pydantic import ValidationError

from glint.agents.debate import NoReportError, Room, current_report, start_and_run
from glint.agents.store import DebateRecord
from glint.contracts.enums import DebateStatus, LedgerEventType, TradeAction
from glint.contracts.room import ProposalRequest
from glint.contracts.screen import Screen
from glint.fund import book as books
from glint.fund import engine, ledger
from glint.fund import store as funds
from glint.llm.budget import run_spent
from glint.llm.client import PlainReason
from glint.screen.engine import registry_for_build, run_screen
from glint.screen.validate import InvalidScreenError
from glint.user.db import new_id
from glint.user.repos import SavedScreens

BUDGET_REASONS = frozenset(
    {PlainReason.RUN_BUDGET.value, PlainReason.MONTHLY_BUDGET.value, PlainReason.UNPRICED.value,
     PlainReason.NO_API_KEY.value}
)  # fmt: skip


@dataclass(frozen=True)
class Candidate:
    ticker: str
    cik: str
    screen: str


@dataclass
class RunResult:
    run_id: str
    session: str
    debates: list[DebateRecord] = field(default_factory=list[DebateRecord])
    skipped: list[tuple[str, str]] = field(default_factory=list[tuple[str, str]])
    stopped: str | None = None  # why the run stopped early
    cost_usd: float = 0.0


def candidates(
    cur: duckdb.DuckDBPyConnection, con: sqlite3.Connection, owner_id: str
) -> tuple[list[Candidate], list[tuple[str, str]]]:
    """(candidates in order, screens that couldn't run and why)."""
    registry = registry_for_build(cur)
    out: list[Candidate] = []
    problems: list[tuple[str, str]] = []
    seen: set[str] = set()
    for saved in SavedScreens(con, owner_id).all():
        try:
            screen = Screen.model_validate(saved.screen_json)
            rows = run_screen(cur, screen, registry).response.results
        except (ValidationError, InvalidScreenError) as exc:
            problems.append((saved.name, f"the screen doesn't run on this build: {exc}"))
            continue
        for r in rows:
            if r.cik not in seen:
                seen.add(r.cik)
                out.append(Candidate(r.ticker, r.cik, saved.name))
    return out, problems


def proposed_this_session(
    con: sqlite3.Connection, owner_id: str, fund_id: str, session: str
) -> set[str]:
    """CIKs with a PROPOSAL event at this session."""
    return {
        str(e.payload.get("cik"))
        for e in ledger.events(con, owner_id, fund_id, types=(LedgerEventType.PROPOSAL,))
        if e.session is not None and e.session.isoformat() == session
    }


def run(room: Room, cur: duckdb.DuckDBPyConnection) -> RunResult:
    """One run: debates up to the day's quota, within the run budget."""
    owner = room.owner_id
    run_id = room.run_id or new_id()
    room.run_id = run_id
    session = room.clock.session()
    result = RunResult(run_id=run_id, session=session.isoformat())
    quota = room.config.debate.max_proposals_per_day
    if quota is None:
        raise ValueError("max_proposals_per_day isn't set in config/agents.yaml (principle 8)")
    if room.gateway.transport is None:
        result.stopped = "no model: ANTHROPIC_API_KEY isn't set"
        return result
    with closing(room.connect()) as con:
        fund = funds.current(con, owner)
        if fund is None:
            result.stopped = "no fund yet: start one with `glint fund init`"
            return result
        engine.advance(con, owner, fund.id, room.prices, session)
        found, problems = candidates(cur, con, owner)
        result.skipped.extend(problems)
        done_today = proposed_this_session(con, owner, fund.id, session.isoformat())
    if not found and not problems:
        result.stopped = "no candidates: save a screen first"
    for c in found:
        if len(done_today) >= quota:
            result.stopped = f"the day's quota of {quota} proposals is met"
            break
        if c.cik in done_today:
            result.skipped.append((c.ticker, "already debated this session"))
            continue
        why, held = _precheck(room, c, fund, session)
        if why == BUDGET_SPENT:
            result.stopped = why
            break
        if why is not None:
            result.skipped.append((c.ticker, why))
            continue
        action = TradeAction.ADD if held else TradeAction.BUY
        try:
            record = start_and_run(room, ProposalRequest(ticker=c.ticker, action=action))
        except Exception as exc:  # the debate ended with a room_error row; go on to the next
            result.skipped.append((c.ticker, f"the debate stopped on an error: {exc}"))
            done_today.add(c.cik)
            continue
        result.debates.append(record)
        done_today.add(c.cik)
        if record.status is DebateStatus.WITHHELD and _budget_stop(record):
            result.stopped = "the model budget is spent (or no model is reachable)"
            break
    with closing(room.connect()) as con:
        result.cost_usd = run_spent(con, owner, run_id)
    return result


BUDGET_SPENT = "the run's model budget is spent"


def _precheck(
    room: Room, c: Candidate, fund: funds.FundRecord, session: date
) -> tuple[str | None, bool]:
    """(why the candidate can't be debated now, or None; whether the fund holds it)."""
    owner = room.owner_id
    with closing(room.connect()) as con:
        try:
            current_report(con, owner, c.cik, room.prices.build_id, None)
        except NoReportError as exc:
            return exc.message, False
        if run_spent(con, owner, room.run_id) >= room.gateway.cfg.run_budget_usd:
            return BUDGET_SPENT, False
        held = c.ticker in funds_holdings(con, owner, fund.id, fund.starting_capital, session)
    return None, held


def funds_holdings(
    con: sqlite3.Connection, owner_id: str, fund_id: str, capital: float, session: date
) -> list[str]:
    return sorted(books.book_at(con, owner_id, fund_id, capital, session).positions)


def _budget_stop(record: DebateRecord) -> bool:
    withheld = [t for t in record.turns if t.turn.withheld]
    return any(t.inputs.get("withheld_because") in BUDGET_REASONS for t in withheld)
