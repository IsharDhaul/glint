"""The holding review as a debate (WT-66 step 3), on planted answers: a hold is one turn and one
REVIEW event; a trade goes through every check to "Your decision", and fills at the next close.
The no-new-evidence rule is in `test_review_evidence.py`, the triggers on a fund's own rows in
`test_review_due.py`."""

from contextlib import closing
from datetime import timedelta

import pytest

from glint.agents import store
from glint.agents.debate import DecisionError, decide, run_debate, terms
from glint.agents.runner import review_run
from glint.agents.store import RoomError
from glint.contracts.enums import (
    AgentRole,
    DebateKind,
    DebateStatus,
    DecisionOutcome,
    HoldReason,
    LedgerEventType,
    LimitStage,
    NoActionReason,
    OrderSide,
    ProposalAction,
    ReviewTriggerKind,
)
from glint.fund import book as books
from tests.agents.conftest import (
    Held,
    claim,
    filing_item,
    hold_answer,
    pm_answer,
    risk_answer,
    say_review,
    sent_inputs,
    text_item,
    trade_answer,
)

WEEK = 5  # sessions: seven calendar days after the decision is at most five sessions later


def due_session(h: Held) -> int:
    """How many sessions after the fill the first scheduled review falls due."""
    n = 0
    while (h.session(n) - h.decided).days < 7:
        n += 1
    return n


# --- Hold ------------------------------------------------------------------------------------------


def test_a_hold_is_one_turn_one_review_event_and_no_order(held: Held) -> None:
    h = held
    h.go(due_session(h))
    say_review(h.s.transport, "hold", hold_answer(h.s.ticker))
    before = len(h.events())
    run = review_run(h.room)

    [rec] = run.debates
    assert rec.kind is DebateKind.REVIEW and rec.status is DebateStatus.NO_ACTION
    assert rec.proposal.action is ProposalAction.HOLD
    assert rec.proposal.size == pytest.approx(h.weight())  # it opens at the holding's weight
    assert [t.kind for t in rec.triggers] == [ReviewTriggerKind.SCHEDULED]
    assert rec.decision is None and rec.checks == []

    # One model call: the analyst's. No risk manager, no PM.
    assert h.s.transport.roles_sent() == [AgentRole.ANALYST]
    [turn] = rec.turns
    assert turn.turn.no_action is not None and not turn.turn.no_action.forced
    assert turn.turn.no_action.reason is NoActionReason.NO_NEW_EVIDENCE
    assert turn.turn.p_thesis == 0.6 and turn.turn.cited_evidence == []

    # The ledger: the opening, then one REVIEW event. No NO_ACTION, no check, no order.
    new = h.events()[before:]
    assert [e.event_type for e in new] == [LedgerEventType.PROPOSAL, LedgerEventType.REVIEW]
    opening, review = new
    assert opening.payload["kind"] == "review" and opening.payload["action"] == "hold"
    assert opening.payload["triggers"][0]["kind"] == "scheduled"
    assert review.ref_kind == "agent_turn" and review.ref_id == turn.id
    assert review.payload["answer"] == "hold" and review.payload["hold"] is True
    assert review.payload["forced"] is False and review.payload["reason"] == "NO_NEW_EVIDENCE"
    assert review.payload["p_thesis"] == 0.6 and review.payload["min_p_thesis"] is None
    assert review.payload["turns"][0]["prompt_version"].startswith("1+rules.")
    assert review.payload["cost_usd"] >= 0
    with closing(h.room.connect()) as con:
        orders = con.execute("SELECT count(*) FROM orders").fetchone()[0]
    assert orders == 1  # the buy that opened the position, and nothing since


def test_a_hold_can_say_the_thesis_is_intact_and_cite_what_it_read(held: Held) -> None:
    h = held
    day = h.go(due_session(h))
    quote = "We now expect full-year revenue growth of about ten percent."
    h.evidence.planted = [
        filing_item("0000000001-25-000042", day),
        text_item("0000000001-25-000042", day, quote),
    ]
    cited = h.evidence.planted[1].id
    say_review(
        h.s.transport,
        "hold",
        hold_answer(
            h.s.ticker,
            reason="THESIS_INTACT",
            whats_new="A results release came out since the last look.",
            explanation=f'The release says "{quote}", which leaves the thesis where it was.',
            cited_evidence=[cited],
        ),
    )
    [rec] = review_run(h.room).debates
    turn = rec.turns[0].turn
    assert rec.status is DebateStatus.NO_ACTION
    assert turn.no_action is not None and turn.no_action.reason is HoldReason.THESIS_INTACT
    assert turn.cited_evidence == [cited]
    assert {t.kind for t in rec.triggers} == {
        ReviewTriggerKind.SCHEDULED,
        ReviewTriggerKind.NEW_EVIDENCE,
    }
    review = h.events(LedgerEventType.REVIEW)[-1]
    assert review.payload["evidence_cited"] == [cited]
    assert review.payload["evidence_shown"] == ["filing:0000000001-25-000042"]
    assert review.payload["new_basis"] == {"evidence": [cited]}
    # The debate reads back through the contract with its kind and its reasons.
    debate = rec.debate()
    assert debate.kind is DebateKind.REVIEW and len(debate.triggers) == 2


# --- A trade ---------------------------------------------------------------------------------------


def plant_trim(h: Held, size: float, evidence: list[str]) -> None:
    c = claim(h.s)
    say_review(
        h.s.transport, "trade", trade_answer(h.s.ticker, c, "trim", size, cited_evidence=evidence)
    )
    h.s.transport.say(AgentRole.RISK, risk_answer(size))
    h.s.transport.say(AgentRole.PM, pm_answer("approve", size))


def test_a_trade_goes_through_every_check_to_your_decision_and_fills(held: Held) -> None:
    h = held
    day = h.go(due_session(h))
    h.evidence.planted = [
        filing_item("0000000001-25-000042", day),
        text_item("0000000001-25-000042", day, "We are lowering our full-year outlook."),
    ]
    cited = h.evidence.planted[1].id
    weight = h.weight()
    plant_trim(h, 0.03, [cited])
    [rec] = review_run(h.room).debates

    # Analyst, limit check, risk, PM: then it waits for the person. Nothing has traded.
    assert rec.kind is DebateKind.REVIEW and rec.status is DebateStatus.AWAITING_DECISION
    assert h.s.transport.roles_sent() == [AgentRole.ANALYST, AgentRole.RISK, AgentRole.PM]
    assert [c.check.stage for c in rec.checks] == [LimitStage.PROPOSAL]
    t = terms(rec)
    assert t.current == pytest.approx(weight) and t.checked == pytest.approx(0.03)
    assert t.pm_size == pytest.approx(0.03)
    kinds = [e.event_type for e in h.events()]
    assert kinds.count(LedgerEventType.REVIEW) == 1 and kinds.count(LedgerEventType.ORDER) == 1
    review = h.events(LedgerEventType.REVIEW)[-1]
    assert review.payload["answer"] == "trim" and review.payload["hold"] is False
    assert review.payload["new_basis"] == {"evidence": [cited]}

    # The risk manager and the PM read the review the analyst read, and what its trade cites.
    risk_inputs = sent_inputs(h.s.transport.sent[1])
    assert risk_inputs["review"]["why_now"] == [t.detail for t in rec.triggers]
    assert risk_inputs["proposal"]["cited_evidence"] == [cited]
    assert "holding review" in risk_inputs["review"]["what_this_is"]
    assert sent_inputs(h.s.transport.sent[2])["review"]["regime"]["benchmark"] == "SPY"

    # Your decision: the final limit check runs, and a paper sell order is placed.
    done = decide(h.room, rec.proposal.id, DecisionOutcome.APPROVE, reason="Agreed")
    assert done.status is DebateStatus.DECIDED
    assert [c.check.stage for c in done.checks] == [LimitStage.PROPOSAL, LimitStage.DECISION]
    with closing(h.room.connect()) as con:
        order = con.execute("SELECT side, quantity FROM orders ORDER BY rowid DESC").fetchone()
        shares = books.book_at(
            con, h.room.owner_id, h.s.fund_id, 1_000_000.0, h.s.clock.session()
        ).quantity(h.s.ticker)
    assert order["side"] == OrderSide.SELL.value and 0 < order["quantity"] < shares

    # It fills at the next close, and the holding is smaller.
    h.go(due_session(h) + 1)
    assert h.weight() == pytest.approx(0.03, abs=0.003)
    assert h.events(LedgerEventType.FILL)[-1].session == h.s.clock.session()


def test_a_review_runs_only_from_the_review_command(held: Held) -> None:
    h = held
    h.go(due_session(h))
    say_review(h.s.transport, "hold", hold_answer(h.s.ticker))
    [rec] = review_run(h.room).debates
    with pytest.raises(RoomError, match="already run"):
        run_debate(h.room, rec.proposal.id)
    # A hold has no trade to decide.
    with pytest.raises(DecisionError):
        decide(h.room, rec.proposal.id, DecisionOutcome.APPROVE, size=0.01)
    with closing(h.room.connect()) as con:
        assert store.read(con, h.room.owner_id, h.debate_id).kind is DebateKind.PROPOSAL
    assert timedelta(days=7) <= h.s.clock.session() - h.decided
