"""Findings from the review subagent (§8.8), each pinned by a test."""

from contextlib import closing

import pytest

from glint.agents import inputs as ins
from glint.agents import store
from glint.agents.debate import (
    DecisionError,
    decide,
    open_debate,
    run_debate,
    start_and_run,
)
from glint.contracts.enums import (
    AgentRole,
    DebateStatus,
    DecisionOutcome,
    FundMode,
    LedgerEventType,
)
from glint.contracts.room import ProposalRequest
from glint.fund import ledger
from glint.fund import mandate as mandates
from glint.fund import store as funds
from tests.agents.conftest import Setup, analyst_answer, claim, pm_answer, risk_answer


def plant_buy(s: Setup, size: float, *, action: str = "buy") -> None:
    c = claim(s)
    s.transport.say(AgentRole.ANALYST, analyst_answer(s.ticker, c, size=size, action=action))
    s.transport.say(AgentRole.RISK, risk_answer(size, concerns=[]))
    s.transport.say(AgentRole.PM, pm_answer("approve", size))


def weight_with_pending(s: Setup) -> float:
    with closing(s.room.connect()) as con:
        f = funds.get(con, s.room.owner_id, s.fund_id)
        state = ins.fund_state(
            con, s.room.owner_id, f, s.room.prices, session=s.clock.session(), ticker=s.ticker
        )
    return state.weight(s.ticker)


def orders(s: Setup) -> int:
    with closing(s.room.connect()) as con:
        evs = ledger.events(con, s.room.owner_id, s.fund_id, types=(LedgerEventType.ORDER,))
    return len(evs)


def test_a_second_approval_in_the_session_sees_the_first_order(setup: Setup) -> None:
    """Finding A: pending orders are part of the book the checker reads (principle 11)."""
    s = setup
    plant_buy(s, 0.10)
    first = start_and_run(s.room, ProposalRequest(ticker=s.ticker))
    decide(s.room, first.proposal.id, DecisionOutcome.APPROVE)
    assert weight_with_pending(s) == pytest.approx(0.10, abs=0.002)

    plant_buy(s, 0.30, action="add")
    second = start_and_run(s.room, ProposalRequest(ticker=s.ticker))
    assert second.proposal.size == pytest.approx(0.10, abs=0.002)  # opens at the pending weight
    decide(s.room, second.proposal.id, DecisionOutcome.APPROVE)
    with closing(s.room.connect()) as con:
        cap = mandates.current_mandate(con, s.room.owner_id, s.fund_id).limits.single_name_max
    assert weight_with_pending(s) <= cap + 1e-6  # not 10% + 15%


def test_one_decision_per_debate(setup: Setup) -> None:
    """Finding B: a second decision (a double click) is refused, and places no second order."""
    s = setup
    plant_buy(s, 0.05)
    rec = start_and_run(s.room, ProposalRequest(ticker=s.ticker))
    decide(s.room, rec.proposal.id, DecisionOutcome.APPROVE)
    with pytest.raises(DecisionError):
        decide(s.room, rec.proposal.id, DecisionOutcome.APPROVE)
    with closing(s.room.connect()) as con, pytest.raises(store.DecisionTakenError):
        store.insert_decision(  # the race itself: the status read passed, the row didn't
            con, s.room.owner_id, proposal_id=rec.proposal.id, mode=FundMode.HUMAN, actor="x",
            outcome=DecisionOutcome.APPROVE, size=0.05, reason=None, exit_triggers=[],
        )  # fmt: skip
    assert orders(s) == 1


def test_a_buy_approval_never_sells(setup: Setup) -> None:
    """Bug 1: the decision is checked against today's weight, not the opening weight."""
    s = setup
    plant_buy(s, 0.06)
    late = start_and_run(s.room, ProposalRequest(ticker=s.ticker))  # opens at 0%
    plant_buy(s, 0.10)
    early = start_and_run(s.room, ProposalRequest(ticker=s.ticker))  # also opens at 0%
    decide(s.room, early.proposal.id, DecisionOutcome.APPROVE)  # the fund now holds 10%
    with pytest.raises(DecisionError, match="would not add"):
        decide(s.room, late.proposal.id, DecisionOutcome.APPROVE)  # 6% would sell
    assert orders(s) == 1


def test_an_error_mid_debate_ends_it_with_a_row(setup: Setup) -> None:
    """Bug 2: a debate that raises is withheld with the error, never left running."""
    s = setup
    s.transport.say(AgentRole.ANALYST, analyst_answer(s.ticker, claim(s), size=0.05))
    rec = open_debate(s.room, ProposalRequest(ticker=s.ticker))  # no risk answer planted
    with pytest.raises(AssertionError):
        run_debate(s.room, rec.proposal.id)
    with closing(s.room.connect()) as con:
        after = store.read(con, s.room.owner_id, rec.proposal.id)
    assert after.status is DebateStatus.WITHHELD
    assert after.decision is not None and after.decision.decision.actor == store.ROOM_ERROR
    assert "stopped on an error" in (after.decision.decision.reason or "")
    assert orders(s) == 0


def test_autonomous_mode_waits_for_a_human_until_the_gate(setup: Setup) -> None:
    """Bug 3: with the fund in autonomous mode but WT-35's gate closed, the debate awaits you."""
    s = setup
    with closing(s.room.connect()) as con:
        ledger.append(
            con, s.room.owner_id, s.fund_id, LedgerEventType.MODE_CHANGE,
            {"from": "human", "to": "autonomous", "reason": "test"}, session=s.clock.session(),
        )  # fmt: skip
    plant_buy(s, 0.05)
    rec = start_and_run(s.room, ProposalRequest(ticker=s.ticker))
    assert rec.status is DebateStatus.AWAITING_DECISION and rec.decision is None
