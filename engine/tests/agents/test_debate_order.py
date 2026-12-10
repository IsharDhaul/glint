"""A debate names its order, the session it fills at, and the build its figures came from
(CONTRACT after WT-54). All three are read from rows the room already wrote, so a debate decided
before the fields existed reads them too; nothing here is computed or guessed."""

from contextlib import closing

import duckdb

from glint.agents import store
from glint.agents.debate import decide, start_and_run
from glint.agents.runner import review_run
from glint.contracts.enums import (
    AgentRole,
    DebateKind,
    DebateStatus,
    DecisionOutcome,
    LedgerEventType,
)
from glint.contracts.room import ProposalRequest
from glint.fund import engine, ledger
from glint.research.store import get_report
from tests.agents.conftest import (
    Held,
    Setup,
    analyst_answer,
    claim,
    happy,
    hold_answer,
    plain_report,
    say_review,
)


def events(s: Setup, kind: LedgerEventType) -> list[ledger.LedgerEvent]:
    with closing(s.room.connect()) as con:
        return ledger.events(con, s.room.owner_id, s.fund_id, types=(kind,))


def report_row_build(s: Setup) -> str:
    with closing(s.room.connect()) as con:
        row = con.execute(
            "SELECT build_id FROM research_reports WHERE id = ?", (s.report_id,)
        ).fetchone()
    return str(row["build_id"])


def test_an_approved_debate_names_the_order_the_broker_placed_and_its_fill_session(
    setup: Setup,
) -> None:
    s = setup
    happy(s)
    rec = start_and_run(s.room, ProposalRequest(ticker=s.ticker))
    assert rec.status is DebateStatus.AWAITING_DECISION
    assert rec.debate().order is None  # null until decided
    assert rec.debate().report_build_id == report_row_build(s)

    done = decide(s.room, rec.proposal.id, DecisionOutcome.APPROVE, reason="Agreed")
    order = done.debate().order
    assert order is not None
    [placed] = events(s, LedgerEventType.ORDER)
    # The order is the broker's, and the session is the one the broker set by its rule: the
    # first session after the later of the session it was placed after and the decision date.
    assert order.id == placed.ref_id
    assert order.fill_session.isoformat() == placed.payload["fills_at_close_of"]
    rule = s.room.prices.next_session(max(s.clock.session(), s.clock.now().date()))
    assert order.fill_session == rule == s.sessions[-1]

    # It fills at that session's close.
    with closing(s.room.connect()) as con:
        engine.advance(con, s.room.owner_id, s.fund_id, s.room.prices, s.sessions[-1])
    [fill] = events(s, LedgerEventType.FILL)
    assert fill.session == order.fill_session


def test_a_rejection_and_a_no_action_place_no_order(setup: Setup) -> None:
    s = setup
    happy(s)
    rejected = decide(
        s.room,
        start_and_run(s.room, ProposalRequest(ticker=s.ticker)).proposal.id,
        DecisionOutcome.REJECT,
        reason="Not now",
    )
    assert rejected.status is DebateStatus.DECIDED and rejected.debate().order is None

    s.transport.say(AgentRole.ANALYST, analyst_answer(s.ticker, claim(s), p_thesis=0.1))
    passed = start_and_run(s.room, ProposalRequest(ticker=s.ticker))
    assert passed.status is DebateStatus.NO_ACTION
    assert passed.debate().order is None
    assert passed.debate().report_build_id == report_row_build(s)


def test_a_hold_places_no_order(held: Held) -> None:
    h = held
    n = 0
    while (h.session(n) - h.decided).days < 7:  # the first scheduled review
        n += 1
    h.go(n)
    say_review(h.s.transport, "hold", hold_answer(h.s.ticker))
    [rec] = review_run(h.room).debates
    assert rec.kind is DebateKind.REVIEW and rec.status is DebateStatus.NO_ACTION
    assert rec.debate().order is None
    assert rec.debate().report_build_id is not None


def test_the_build_is_the_reports_not_the_latest_one(
    setup: Setup, cur: duckdb.DuckDBPyConnection
) -> None:
    """After a refresh the company has a newer report on another build: the debate still names
    the build of the report its agents read."""
    s = setup
    happy(s)
    rec = start_and_run(s.room, ProposalRequest(ticker=s.ticker))
    newer = plain_report(cur, s.cik, s.room.user_db, build_id="20991231T000000Z")
    with closing(s.room.connect()) as con:
        assert get_report(con, s.room.owner_id, newer) is not None
        again = store.read(con, s.room.owner_id, rec.proposal.id)
    assert again.proposal.report_id == s.report_id != newer
    assert again.debate().report_build_id == report_row_build(s) != "20991231T000000Z"


def test_a_debate_with_no_report_names_no_build(setup: Setup) -> None:
    s = setup
    with closing(s.room.connect()) as con, ledger.transaction(con):
        pid = store.insert_proposal(
            con, s.room.owner_id, fund_id=s.fund_id, ticker=s.ticker, cik=s.cik,
            action=ProposalRequest(ticker=s.ticker).action,
            direction=ProposalRequest(ticker=s.ticker).direction, size=0.0, report_id=None,
        )  # fmt: skip
        rec = store.read(con, s.room.owner_id, pid)
    assert rec.debate().report_build_id is None and rec.debate().order is None
