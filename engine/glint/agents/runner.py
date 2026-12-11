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
5. The run's debates are scheduled work (WT-68): at the spend ladder's essential step the run
   proposes nothing and says why. A debate started with `--ticker` or from the room page is
   work a person started and still runs.

Without a reachable model (no key) the run proposes nothing and says why: a debate with no
model would only be withheld turns.

`glint fund review` (WT-66) is the second candidate source, below: the fund's own holdings, each
one a trigger makes due. A review doesn't count against `max_proposals_per_day` (it has its own
cap, `reviews.max_per_session`), and a name reviewed this session isn't also proposed.
"""

import asyncio
import sqlite3
from collections.abc import Callable
from contextlib import closing
from dataclasses import dataclass, field
from datetime import date, timedelta

import duckdb
from pydantic import ValidationError

from glint.agents import inputs as ins
from glint.agents import triggers as tr
from glint.agents.debate import (
    NoReportError,
    Room,
    current_report,
    open_review,
    review_thresholds,
    run_debate,
    start_and_run,
    start_review,
)
from glint.agents.roles import REVIEW_PURPOSE
from glint.agents.store import DebateRecord, RoomError
from glint.agents.store import read as read_debate
from glint.contracts.enums import (
    DebateKind,
    DebateStatus,
    LedgerEventType,
    NextReviewNoteCode,
    NextReviewStatus,
    TradeAction,
)
from glint.contracts.room import NextReview, NextReviewNote, ProposalRequest, ReviewTrigger
from glint.contracts.screen import Screen
from glint.core.errors import GlintError
from glint.core.http import SecGateway
from glint.core.paths import Paths
from glint.evidence import service as evidence
from glint.evidence.availability import Calendar, available_from
from glint.evidence.config import EvidenceConfig
from glint.evidence.config import load_config as load_evidence_config
from glint.evidence.filings import filings_since
from glint.fund import book as books
from glint.fund import engine, ledger
from glint.fund import mandate as mandates
from glint.fund import store as funds
from glint.fund.broker import pending_orders
from glint.fund.prices import PriceBook
from glint.llm.batch import BatchCollected, BatchRun, BatchTransport, deadline_at
from glint.llm.budget import run_spent
from glint.llm.client import Gateway, PlainReason
from glint.llm.ladder import Work
from glint.llm.transport import ModelCallError
from glint.research.digest import Digest
from glint.screen.engine import registry_for_build, run_screen
from glint.screen.validate import InvalidScreenError
from glint.user.db import new_id
from glint.user.repos import SavedScreens

BUDGET_REASONS = frozenset(
    {PlainReason.RUN_BUDGET.value, PlainReason.MONTHLY_BUDGET.value, PlainReason.UNPRICED.value,
     PlainReason.NO_API_KEY.value, PlainReason.SPEND_LADDER.value}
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
    """CIKs with a proposal's PROPOSAL event at this session. A holding review opens with one
    too, but isn't a proposal: it has its own cap (`reviewed_this_session`)."""
    return {
        str(e.payload.get("cik"))
        for e in ledger.events(con, owner_id, fund_id, types=(LedgerEventType.PROPOSAL,))
        if e.session is not None
        and e.session.isoformat() == session
        and e.payload.get("kind") != DebateKind.REVIEW.value
    }


def run(room: Room, cur: duckdb.DuckDBPyConnection) -> RunResult:
    """One run: debates up to the day's quota, within the run budget."""
    try:
        return _run(room, cur)
    finally:
        room.work = Work.REQUESTED  # the room goes back to work a person starts


def _run(room: Room, cur: duckdb.DuckDBPyConnection) -> RunResult:
    owner = room.owner_id
    run_id = room.run_id or new_id()
    # nobody asked for these debates, so they are scheduled work: the spend ladder may stop them
    room.run_id, room.work = run_id, Work.SCHEDULED
    session = room.clock.session()
    result = RunResult(run_id=run_id, session=session.isoformat())
    quota = _quota(room)
    if room.gateway.transport is None:
        result.stopped = "no model: ANTHROPIC_API_KEY isn't set"
        return result
    with closing(room.connect()) as con:
        fund = funds.current(con, owner)
        if fund is None:
            result.stopped = "no fund yet: start one with `glint fund init`"
            return result
        engine.advance(con, owner, fund.id, room.prices, session)
        result.stopped = _ladder_stop(room, run_id, fund.id)
        if result.stopped is not None:  # the fills above still happen: they cost no model call
            return result
        found, problems = candidates(cur, con, owner)
        result.skipped.extend(problems)
        done_today, reviewed = _done(con, owner, fund.id, session)
    if not found and not problems:
        result.stopped = "no candidates: save a screen first"
    for c in found:
        if len(done_today) >= quota:
            result.stopped = f"the day's quota of {quota} proposals is met"
            break
        if c.cik in done_today or c.cik in reviewed:
            how = "debated" if c.cik in done_today else "reviewed"
            result.skipped.append((c.ticker, f"already {how} this session"))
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


def _quota(room: Room) -> int:
    quota = room.config.debate.max_proposals_per_day
    if quota is None:
        raise ValueError("max_proposals_per_day isn't set in config/agents.yaml (principle 8)")
    return quota


def _done(
    con: sqlite3.Connection, owner: str, fund_id: str, session: date
) -> tuple[set[str], set[str]]:
    """(CIKs proposed this session, CIKs reviewed this session)."""
    day = session.isoformat()
    return (
        proposed_this_session(con, owner, fund_id, day),
        reviewed_this_session(con, owner, fund_id, day),
    )


def _ladder_stop(room: Room, run_id: str, fund_id: str) -> str | None:
    """Why the spend ladder holds the whole run back (one event), or None (WT-68)."""
    hold = room.gateway.hold(Work.SCHEDULED, run_id=run_id, ref_kind="fund", ref_id=fund_id)
    return None if hold is None else hold.message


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


# --- Holding reviews (WT-66) ---------------------------------------------------------------------
#
# `glint fund review`: the second candidate source. `run` above takes names from saved screens;
# this takes the fund's own holdings, each one that a trigger makes due (`agents/triggers.py`).

EVIDENCE_LOOKBACK_DAYS = 7
"""How far before the position's decision the filing list is read from. A filing accepted after a
close is available from the next session, so one from just before the decision can still be new
to the holding; a week covers a long weekend. The rule that decides is `triggers.new_filings`.
Plumbing, not a threshold."""


GAP_NOTES = frozenset({"not_fetched", "risk_headings_unread", "press_release_empty"})
"""WT-65's notes that say a filing's text couldn't be read this time. Such a filing is listed
in a review but stays open: the next review reads what is still unread."""

ROUTINE_NOTES = frozenset({"press_release", "press_release_also", "risk_headings_compared"})
"""WT-65's notes that say how something was found, not that something is missing. A review is
told only what it couldn't be shown."""


@dataclass
class SecEvidence:
    """WT-65's filing evidence for a holding review, from the SEC download already on disk.

    `filings` reads the submissions index only: no document is fetched and no model is asked,
    so a dry run costs nothing. `items` is `glint evidence`'s own report: it fetches the 8-Ks
    not cached yet and asks the fast model which press-release sentences are about the outlook.
    Availability is computed here on every call, from this build's calendar: it is never stored
    and never read back (decisions/WT-65.md)."""

    paths: Paths
    prices: PriceBook
    labeller: Gateway | None
    cfg: EvidenceConfig = field(default_factory=load_evidence_config)
    sec: Callable[[], SecGateway] = SecGateway  # opened only when a document must be fetched

    def _calendar(self) -> Calendar:
        p = self.prices
        source = (
            f"build {p.build_id}: {p.benchmark} sessions {p.calendar[0]} to {p.latest}, then"
            " weekdays (as the broker expects)"
        )
        return Calendar(sessions=p, source=source)

    def filings(self, ticker: str, since: date) -> list[tr.Filing]:
        company = evidence.resolve_company(ticker, self.paths)
        sub, _ = evidence.load_submission(company, self.paths)
        out: list[tr.Filing] = []
        for f in filings_since(sub, since, self.cfg).filings:
            day, _ = available_from(
                f.accepted_at, f.filing_date, self.prices, self.cfg.availability
            )
            out.append(tr.Filing(ins.filing_id(f.accession), f.form, f.items, day))
        return out

    def items(
        self,
        ticker: str,
        since: date,
        *,
        run_id: str | None,
        work: Work = Work.REQUESTED,
        labels: BatchRun | None = None,
    ) -> ins.Evidence:
        report = asyncio.run(
            evidence.build_report(
                ticker, since, paths=self.paths, calendar=self._calendar(), sec=self.sec,
                labeller=self.labeller, cfg=self.cfg, run_id=run_id,
                no_llm_reason="no model gateway", work=work, batch=labels,
            )
        )  # fmt: skip
        notes = [f"{n.accession}: {n.message}" for n in report.notes if n.code not in ROUTINE_NOTES]
        notes += [
            f"{run.accession}: outlook sentences weren't found ({run.status}: {run.reason})"
            for run in report.labels
            if run.status != "labelled"
        ]
        if not report.complete:
            notes.append(
                f"the SEC index's recent block starts {report.covered_from}: filings before"
                " that aren't listed"
            )
        unread = {n.accession for n in report.notes if n.code in GAP_NOTES}
        unread |= {run.accession for run in report.labels if run.status != "labelled"}
        return ins.Evidence(tuple(report.items), tuple(notes), frozenset(unread))


@dataclass
class ReviewRun:
    """One `glint fund review`: what was due and why, and what ran."""

    run_id: str
    session: str
    dry_run: bool
    due: list[tr.Due] = field(default_factory=list[tr.Due])  # run this session, in order
    deferred: list[tr.Due] = field(default_factory=list[tr.Due])  # due, past the session's cap
    quiet: list[tr.Due] = field(default_factory=list[tr.Due])  # no trigger: not reviewed
    debates: list[DebateRecord] = field(default_factory=list[DebateRecord])
    skipped: list[tuple[str, str]] = field(default_factory=list[tuple[str, str]])
    notes: list[str] = field(default_factory=list[str])
    stopped: str | None = None
    cost_usd: float = 0.0


def reviewed_this_session(
    con: sqlite3.Connection, owner_id: str, fund_id: str, session: str
) -> set[str]:
    """CIKs with a holding review opened at this session."""
    return {
        str(e.payload.get("cik"))
        for e in ledger.events(con, owner_id, fund_id, types=(LedgerEventType.PROPOSAL,))
        if e.session is not None
        and e.session.isoformat() == session
        and e.payload.get("kind") == DebateKind.REVIEW.value
    }


def review_candidates(
    room: Room, con: sqlite3.Connection, fund: funds.FundRecord, session: date
) -> tuple[list[tr.Due], list[tuple[str, str]]]:
    """(every holding with the triggers that fired for it, holdings that can't be reviewed and
    why). Reads the ledger, the book, the build's prices and the filing index; asks no model."""
    owner = room.owner_id
    th = review_thresholds(room.config)
    prices = room.prices
    mandate = mandates.current_mandate(con, owner, fund.id)
    book = books.book_at(con, owner, fund.id, fund.starting_capital, session)
    drawdown = ins.drawdown_on(con, owner, fund.id, session)
    found: list[tr.Due] = []
    problems: list[tuple[str, str]] = []
    for ticker in sorted(book.positions):
        if book.quantity(ticker) <= books.QUANTITY_EPSILON:
            continue
        pos = ins.position(con, owner, fund, ticker, session)
        if pos is None:
            problems.append((ticker, "held with no decision on record: nothing to review it by"))
            continue
        waiting = open_trade(con, owner, fund.id, pos.cik, ticker)
        if waiting is not None:
            problems.append((ticker, waiting))
            continue
        last = pos.last_look.session
        fired: list[ReviewTrigger | None] = [
            tr.scheduled(last, session, th.every_days, reviewed=pos.last_look.review)
        ]
        notes: list[str] = []
        if pos.last_look.failed:
            notes.append(
                f"the review of {last} was withheld (no answer was stored); it is tried again"
                " when the next is due, not every session"
            )
        if room.evidence is None:
            notes.append("no evidence source: filings weren't checked")
        else:
            since = pos.opened - timedelta(days=EVIDENCE_LOOKBACK_DAYS)
            try:
                filings = room.evidence.filings(ticker, since)
            except GlintError as exc:
                notes.append(f"filings couldn't be read: {exc.message}")
            else:
                fired.append(tr.new_evidence(filings, pos.opened, session, pos.seen_filings))
        move = tr.price_move(
            ins.daily_returns(prices, ticker, last, session, th.move_sessions),
            last, session, th.move_sigma, th.move_sessions,
        )  # fmt: skip
        fired.append(move.trigger)
        if move.unjudged:
            notes.append(
                f"{move.unjudged} session(s) since the last look couldn't be judged for a price"
                f" move (a missing close, or fewer than {th.move_sessions} returns before it)"
            )
        watched = ins.watches(prices, pos, session)
        fired.append(tr.exit_trigger_near(watched, th.trigger_near))
        blind = sum(1 for w in watched if w.since and w.since[-1][1] is None)
        if blind:
            notes.append(
                f"{blind} exit trigger(s) couldn't be measured at this session (no close for the"
                " name, or none for the benchmark)"
            )
        if drawdown is not None:
            then = ins.drawdown_on(con, owner, fund.id, last)
            brake = mandate.limits.drawdown_brake
            was = None if then is None else then[0]
            fired.append(tr.brake_near(drawdown[0], was, brake, th.brake_near))
        weight = ins.fund_state(con, owner, fund, prices, session=session, ticker=ticker).weight(
            ticker
        )
        found.append(
            tr.Due(
                ticker=ticker,
                cik=pos.cik,
                weight=weight,
                last_look=last,
                reviewed=pos.last_look.review,
                triggers=tuple(t for t in fired if t is not None),
                notes=tuple(notes),
            )
        )
    return found, problems


@dataclass
class NextReviews:
    """Each holding's next review at `session` (`GET /api/fund/reviews/next`)."""

    session: date
    processed_through: date | None
    reviews: list[NextReview]
    notes: list[str]


def next_reviews(room: Room) -> NextReviews | None:
    """When each holding is next reviewed, judged as `review_run(dry_run=True)` judges it: the
    same triggers, the same cap, the same session. Asks no model, fetches no document and
    writes nothing. None when there is no fund.

    A holding due now names what fires; one that isn't is due from its last look +
    `reviews.every_days` (a trigger can make it sooner); one that can't be reviewed says why,
    with no date. Nothing here guesses: the date is a config threshold on a stored date."""
    owner = room.owner_id
    session = room.clock.session()
    with closing(room.connect()) as con:
        fund = funds.current(con, owner)
        if fund is None:
            return None
        processed = engine.last_processed(con, owner, fund.id)
        notes: list[str] = []
        if processed is None or processed < session:
            notes.append(
                f"the fund is processed through {processed}; a review run would first bring it"
                f" to {session}, and fills on the way can change what is due"
            )
        try:
            th = review_thresholds(room.config)
        except RoomError as exc:
            book = books.book_at(con, owner, fund.id, fund.starting_capital, session)
            held = sorted(t for t in book.positions if book.quantity(t) > books.QUANTITY_EPSILON)
            note = NextReviewNote(code=NextReviewNoteCode.CONFIG_UNSET, message=str(exc))
            unset = [
                NextReview(
                    ticker=t,
                    cik=None,
                    status=NextReviewStatus.UNAVAILABLE,
                    due_from=None,
                    note=note,
                )
                for t in held
            ]
            return NextReviews(session, processed, unset, notes)
        found, problems = review_candidates(room, con, fund, session)
        done = reviewed_this_session(con, owner, fund.id, session.isoformat())
        proposed = proposed_this_session(con, owner, fund.id, session.isoformat())
        unavailable: list[NextReview] = []
        for ticker, message in problems:
            pos = ins.position(con, owner, fund, ticker, session)
            code = NextReviewNoteCode.NO_DECISION if pos is None else NextReviewNoteCode.OPEN_TRADE
            unavailable.append(
                NextReview(
                    ticker=ticker,
                    cik=None if pos is None else pos.cik,
                    status=NextReviewStatus.UNAVAILABLE,
                    due_from=None,
                    note=NextReviewNote(code=code, message=message),
                )
            )
    fresh = [d for d in found if d.cik not in done and d.cik not in proposed]
    _, deferred = tr.within_cap(fresh, len(done), th.max_per_session)
    waiting = {d.cik for d in deferred}
    reviews = list(unavailable)
    for d in found:
        base = NextReview(
            ticker=d.ticker,
            cik=d.cik,
            status=NextReviewStatus.SCHEDULED,
            due_from=d.last_look + timedelta(days=th.every_days),
            last_look=d.last_look,
            reviewed=d.reviewed,
            every_days=th.every_days,
            notes=list(d.notes),
        )
        if d.triggers and d in fresh:
            base = base.model_copy(
                update={
                    "status": NextReviewStatus.DUE_NOW,
                    "due_from": session,
                    "triggers": list(d.triggers),
                    "deferred": d.cik in waiting,
                }
            )
        reviews.append(base)
    return NextReviews(session, processed, sorted(reviews, key=lambda r: r.ticker), notes)


def open_trade(
    con: sqlite3.Connection, owner_id: str, fund_id: str, cik: str, ticker: str
) -> str | None:
    """Why a holding can't be reviewed now because a trade in it is still open, or None: a
    debate awaiting a decision, or an approved order waiting to fill. A second debate on the
    name would be decided against a book the first is about to change."""
    if any(o.ticker == ticker for o in pending_orders(con, owner_id, fund_id)):
        return "an order in it is waiting to fill"
    rows = con.execute(
        "SELECT p.id FROM proposals p LEFT JOIN decisions d ON d.proposal_id = p.id"
        " AND d.owner_id = p.owner_id WHERE p.owner_id = ? AND p.fund_id = ? AND p.cik = ?"
        " AND d.id IS NULL ORDER BY p.created_at DESC, p.rowid DESC LIMIT ?",
        (owner_id, fund_id, cik, UNDECIDED_LOOKBACK),
    ).fetchall()
    for r in rows:
        if read_debate(con, owner_id, r["id"]).status is DebateStatus.AWAITING_DECISION:
            return f"a trade on it awaits your decision (debate {r['id']})"
    return None


UNDECIDED_LOOKBACK = 50
"""How many of a company's latest undecided debates are read to find one awaiting a decision.
Holds and no actions have no decision row either, so the list grows by one a review; a debate
can't be left awaiting behind that many later ones, because this check stops new reviews while
it waits. Plumbing, not a threshold."""

ReportMaker = Callable[[str], None]
"""Makes a plain research report (code's digest, no model) on the current build for a ticker."""


def prepare_review(
    room: Room,
    due: tr.Due,
    session: date,
    make_report: ReportMaker | None,
    run_id: str,
    *,
    labels: BatchRun | None = None,
) -> ins.ReviewContext:
    """Everything one review reads: the position, the digest on the current build, and the
    evidence no look has read. Fetches the evidence (and may ask the fast model for the outlook
    sentences, as `room.work`: the review's own kind, so the spend ladder treats a label as the
    review it is part of); raises `NoReportError` when there is no report and none can be made.

    `labels`, a batch not yet submitted: the label calls are queued in it, and the context
    returned is a collection pass's, to be thrown away (the batch pass, `_collect_labels`)."""
    owner = room.owner_id
    th = review_thresholds(room.config)

    def read() -> tuple[ins.Position, Digest]:
        with closing(room.connect()) as con:
            fund = funds.current(con, owner)
            assert fund is not None
            pos = ins.position(con, owner, fund, due.ticker, session)
            if pos is None:
                raise RoomError(f"The fund no longer holds {due.ticker}")
            _, digest = current_report(con, owner, pos.cik, room.prices.build_id, None)
            return pos, digest

    try:
        pos, digest = read()
    except NoReportError:
        if make_report is None:
            raise
        make_report(due.ticker)  # the digest is code's: no model is asked
        pos, digest = read()
    found = ins.Evidence()
    if room.evidence is not None:
        since = pos.opened - timedelta(days=EVIDENCE_LOOKBACK_DAYS)
        try:
            found = room.evidence.items(
                due.ticker, since, run_id=run_id, work=room.work, labels=labels
            )
        except GlintError as exc:
            found = ins.Evidence(notes=(f"the evidence couldn't be read: {exc.message}",))
    return ins.review_context(
        room.prices, pos, session, triggers=due.triggers, digest=digest, found=found, th=th
    )


def _not_yet_debated(
    found: list[tr.Due], reviewed: set[str], proposed: set[str], result: ReviewRun
) -> list[tr.Due]:
    """The holdings with no debate yet this session; the others are listed as skipped. One
    debate a name a session, whichever command opened it."""
    fresh: list[tr.Due] = []
    for d in found:
        if d.cik in reviewed:
            result.skipped.append((d.ticker, "already reviewed this session"))
        elif d.cik in proposed:  # `glint fund run` debated it
            result.skipped.append((d.ticker, "already debated this session"))
        else:
            fresh.append(d)
    return fresh


def review_run(
    room: Room,
    *,
    dry_run: bool = False,
    make_report: ReportMaker | None = None,
    batch: BatchTransport | None = None,
) -> ReviewRun:
    """Review every holding that is due, up to the session's cap, triggered names first.

    `dry_run`: list what is due and why. No model is asked, no document is fetched and nothing
    is written: the fund isn't even advanced, so the list is for the book as it stands.

    `batch` (WT-68, NEBULA.md N7): the analysts' review turns go through the Message Batches API
    at half price. Each review is opened and run up to its analyst's call, which is queued
    instead of sent; the batch is submitted and waited for (until `batch.deadline`, New York
    time); then the reviews run as usual and each analyst turn takes the batch's answer as its
    first attempt, grounded like a live one. A turn not back in time is asked live.

    The evidence's guidance labels go first, in a batch of their own: an analyst reads the
    outlook sentences the labels pick, so its request can't be built until they are back
    (`_collect_labels`). Each label is the review's own `Work`."""
    owner = room.owner_id
    run_id = room.run_id or new_id()
    room.run_id = run_id
    session = room.clock.session()
    result = ReviewRun(run_id=run_id, session=session.isoformat(), dry_run=dry_run)
    th = review_thresholds(room.config)
    with closing(room.connect()) as con:
        fund = funds.current(con, owner)
        if fund is None:
            result.stopped = "no fund yet: start one with `glint fund init`"
            return result
        if dry_run:
            processed = engine.last_processed(con, owner, fund.id)
            if processed is None or processed < session:
                result.notes.append(
                    f"the fund is processed through {processed}; a run would first bring it to"
                    f" {session}, and fills on the way can change what is due"
                )
        else:
            engine.advance(con, owner, fund.id, room.prices, session)
        found, problems = review_candidates(room, con, fund, session)
        done = reviewed_this_session(con, owner, fund.id, session.isoformat())
        proposed = proposed_this_session(con, owner, fund.id, session.isoformat())
    result.skipped.extend(problems)
    fresh = _not_yet_debated(found, done, proposed, result)
    result.quiet = [d for d in fresh if not d.triggers]
    result.due, result.deferred = tr.within_cap(fresh, len(done), th.max_per_session)
    if dry_run or not result.due:
        return result
    if room.gateway.transport is None:
        result.stopped = "no model: ANTHROPIC_API_KEY isn't set"
        return result
    batch_run = _batch_for(room, batch, run_id, result)
    label_run = (
        None if batch_run is None else BatchRun(room.gateway, batch_run.transport, run_id=run_id)
    )
    opened: dict[str, tuple[ins.ReviewContext, str]] = {}  # ticker → (context, proposal id)
    try:
        if batch_run is not None and label_run is not None:
            _collect_labels(
                room, result, session=session, make_report=make_report, run_id=run_id,
                label_run=label_run,
            )  # fmt: skip
            if _before_deadline(room, result):
                _collect_reviews(
                    room, result, session=session, make_report=make_report, run_id=run_id,
                    batch_run=batch_run, opened=opened,
                )  # fmt: skip
        _run_reviews(
            room, result, session=session, make_report=make_report, run_id=run_id,
            opened=opened,
        )  # fmt: skip
    finally:
        for r in (label_run, batch_run):
            if r is not None:
                r.close()
        room.work = Work.REQUESTED
    with closing(room.connect()) as con:
        result.cost_usd = run_spent(con, owner, run_id)
    return result


def review_work(due: tr.Due) -> Work:
    """A review because something happened is triggered work; a routine weekly look is not
    (the spend ladder's reduce step keeps only the first, WT-68)."""
    return Work.REVIEW_TRIGGERED if due.event else Work.REVIEW


def _ladder_skips(room: Room, d: tr.Due, run_id: str) -> str | None:
    hold = room.gateway.hold(
        review_work(d), purpose=REVIEW_PURPOSE, run_id=run_id, ref_kind="holding", ref_id=d.ticker
    )
    return None if hold is None else hold.message


def _batch_for(
    room: Room, transport: BatchTransport | None, run_id: str, result: ReviewRun
) -> BatchRun | None:
    """A batch for this run, or None: no transport, or the deadline has already passed."""
    cfg = room.gateway.cfg
    if transport is None:
        return None
    if cfg.batch_deadline is None or cfg.batch_poll_seconds is None:
        result.notes.append("batch.deadline isn't set in config/llm.yaml: the reviews ran live")
        return None
    now = room.gateway.clock()
    if now >= deadline_at(now, cfg.batch_deadline):
        result.notes.append(
            f"past today's batch deadline ({cfg.batch_deadline:%H:%M} New York): the reviews ran"
            " live"
        )
        return None
    return BatchRun(room.gateway, transport, run_id=run_id)


def _before_deadline(room: Room, result: ReviewRun) -> bool:
    """The labels' batch can take the morning up: past the deadline, the analysts run live."""
    cfg = room.gateway.cfg
    assert cfg.batch_deadline is not None  # `_batch_for` checked it
    now = room.gateway.clock()
    if now < deadline_at(now, cfg.batch_deadline):
        return True
    result.notes.append(
        f"past today's batch deadline ({cfg.batch_deadline:%H:%M} New York) after the labels'"
        " batch: the analysts' turns ran live"
    )
    return False


def _collect_labels(
    room: Room,
    result: ReviewRun,
    *,
    session: date,
    make_report: ReportMaker | None,
    run_id: str,
    label_run: BatchRun,
) -> None:
    """Queue each due review's guidance labels (as the review's `Work`) in a batch of their
    own, submit it and wait. The contexts built here are thrown away: each review's evidence is
    read again after, and each label call then takes the batch's answer, grounded as a live
    one. A label the answer cache holds, or the ladder would hold back, isn't queued (asked
    later, it is a cache hit, or unlabelled with reason `spend_ladder` and one event). If the
    batch fails, or a label isn't back by the deadline, the label is asked live."""
    for d in result.due:
        if room.gateway.would_hold(review_work(d)):
            continue  # the run loop says why (one event)
        room.work = review_work(d)
        try:
            prepare_review(room, d, session, make_report, run_id, labels=label_run)
        except RoomError:
            continue  # the run loop meets the same problem and says so
    if not label_run.queued:
        return
    try:
        label_run.submit()
        outcome = label_run.wait()
    except ModelCallError as exc:
        result.notes.append(f"the labels' batch failed ({exc.message}): they were asked live")
        return
    result.notes.append(
        f"batch {outcome.batch_id}: {outcome.answered} of {outcome.submitted} guidance labels"
        f" answered at the batch price, {outcome.late} not back by"
        f" {outcome.deadline:%H:%M} New York and {outcome.errored} errored (asked live)"
    )


def _collect_reviews(
    room: Room,
    result: ReviewRun,
    *,
    session: date,
    make_report: ReportMaker | None,
    run_id: str,
    batch_run: BatchRun,
    opened: dict[str, tuple[ins.ReviewContext, str]],
) -> None:
    """Open each due review and run it up to its first model call, which is queued if it may
    batch; submit the batch and wait for it. Nothing is asked live here, so every opened review
    reaches the run loop in the same state, and the run loop finishes each one (a review opened
    here never stays running). If the batch fails, the reviews are asked live."""
    for d in result.due:
        if room.gateway.would_hold(review_work(d)):
            continue  # the run loop says why (one event)
        room.work = review_work(d)
        try:
            ctx = prepare_review(room, d, session, make_report, run_id)
            record = open_review(room, ctx)
        except RoomError:
            continue  # the run loop meets the same problem and says so
        opened[d.ticker] = (ctx, record.proposal.id)
        with batch_run.collecting():
            try:
                run_debate(room, record.proposal.id, review=ctx)
            except BatchCollected:
                pass
            except Exception:
                pass
    if not batch_run.queued:
        return
    try:
        batch_run.submit()
        outcome = batch_run.wait()
    except ModelCallError as exc:
        result.notes.append(f"the batch failed ({exc.message}): the reviews ran live")
        return
    result.notes.append(
        f"batch {outcome.batch_id}: {outcome.answered} of {outcome.submitted} analyst"
        f" turns answered at the batch price, {outcome.late} not back by"
        f" {outcome.deadline:%H:%M} New York and {outcome.errored} errored (asked live)"
    )


def _run_reviews(
    room: Room,
    result: ReviewRun,
    *,
    session: date,
    make_report: ReportMaker | None,
    run_id: str,
    opened: dict[str, tuple[ins.ReviewContext, str]],
) -> None:
    """Run each due review. One the batch pass opened is always finished: its analyst answer
    is paid for, and a call the caps or the ladder refuse ends it withheld, so it never stays
    running. Others are held back by the ladder, the run budget or an earlier stop."""
    owner = room.owner_id
    for d in result.due:
        if d.ticker not in opened:
            if result.stopped is not None:
                continue
            held = _ladder_skips(room, d, run_id)
            if held is not None:
                result.skipped.append((d.ticker, held))
                continue
            with closing(room.connect()) as con:
                if run_spent(con, owner, run_id) >= room.gateway.cfg.run_budget_usd:
                    result.stopped = BUDGET_SPENT
                    continue
        room.work = review_work(d)
        try:
            if d.ticker in opened:
                record = _finish_opened(room, *opened[d.ticker])
            else:
                ctx = prepare_review(room, d, session, make_report, run_id)
                record = start_review(room, ctx)
        except RoomError as exc:  # no report, or the holding is gone: say so and go on
            result.skipped.append((d.ticker, exc.message))
            continue
        except Exception as exc:  # the review ended with a room_error row; go on to the next
            result.skipped.append((d.ticker, f"the review stopped on an error: {exc}"))
            continue
        result.debates.append(record)
        if record.status is DebateStatus.WITHHELD and _budget_stop(record):
            result.stopped = (
                result.stopped or "the model budget is spent (or no model is reachable)"
            )


def _finish_opened(room: Room, ctx: ins.ReviewContext, proposal_id: str) -> DebateRecord:
    """Run a review the batch phase opened, unless it already ran there."""
    with closing(room.connect()) as con:
        record = read_debate(con, room.owner_id, proposal_id)
    if record.turns or record.status is not DebateStatus.RUNNING:
        return record
    return run_debate(room, proposal_id, review=ctx)
