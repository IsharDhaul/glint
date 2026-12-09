"""The debate protocol on planted answers (WT-33 steps 2–5): order of play, the limit checker
sizing every trade, withheld turns, the decision and the fill at the next close."""

from contextlib import closing

import orjson
import pytest

from glint.agents import store
from glint.agents.debate import (
    DecisionError,
    NoReportError,
    decide,
    decide_autonomously,
    open_debate,
    run_debate,
    start_and_run,
    terms,
)
from glint.contracts.enums import (
    AgentRole,
    DebateStatus,
    DecisionOutcome,
    Direction,
    LedgerEventType,
    LimitStage,
)
from glint.contracts.room import ProposalRequest
from glint.fund import engine, ledger
from glint.fund import mandate as mandates
from tests.agents.conftest import Setup, analyst_answer, claim, happy, pm_answer, risk_answer


def single_name_max(s: Setup) -> float:
    with closing(s.room.connect()) as con:
        return mandates.current_mandate(con, s.room.owner_id, s.fund_id).limits.single_name_max


def events(s: Setup) -> list[ledger.LedgerEvent]:  # type: ignore[name-defined]
    with closing(s.room.connect()) as con:
        return ledger.events(con, s.room.owner_id, s.fund_id)


def test_end_to_end_resize_approve_fill(setup: Setup) -> None:
    s = setup
    happy(s)
    rec = start_and_run(s.room, ProposalRequest(ticker=s.ticker))
    assert rec.status is DebateStatus.AWAITING_DECISION
    assert s.transport.roles_sent() == [AgentRole.ANALYST, AgentRole.RISK, AgentRole.ANALYST,
                                        AgentRole.PM]  # fmt: skip

    # The limit checker cut the analyst's 30% to the single-name limit (or less).
    first = rec.checks[0].check
    assert first.stage is LimitStage.PROPOSAL and not first.passed
    assert first.max_size <= single_name_max(s) + 1e-9
    assert [c.check.stage for c in rec.checks] == [LimitStage.PROPOSAL, LimitStage.REVISION]
    t = terms(rec)
    assert t.checked == pytest.approx(0.06) and t.pm_size == pytest.approx(0.06)

    done = decide(s.room, rec.proposal.id, DecisionOutcome.APPROVE, reason="Agreed")
    assert done.status is DebateStatus.DECIDED
    assert done.decision is not None and done.decision.decision.size == pytest.approx(0.06)
    assert done.decision.decision.exit_triggers == ["stop_loss:-0.15"]
    assert done.checks[-1].check.stage is LimitStage.DECISION

    # The order fills at the next session's close.
    with closing(s.room.connect()) as con:
        engine.advance(con, s.room.owner_id, s.fund_id, s.room.prices, s.sessions[-1])
    kinds = [e.event_type for e in events(s)]
    for k in (LedgerEventType.PROPOSAL, LedgerEventType.LIMIT_CHECK, LedgerEventType.DECISION,
              LedgerEventType.ORDER, LedgerEventType.FILL):  # fmt: skip
        assert k in kinds
    fill = next(e for e in events(s) if e.event_type is LedgerEventType.FILL)
    assert fill.session == s.sessions[-1]

    # The DECISION event names every turn with its model, prompt version and inputs.
    decision = next(e for e in events(s) if e.event_type is LedgerEventType.DECISION)
    turns = decision.payload["turns"]
    assert [x["agent"] for x in turns] == ["analyst", "risk", "analyst", "pm"]
    for x in turns:
        assert x["model"] and x["prompt_version"].startswith("3+rules.")
        assert x["grounded"] is True and x["build_id"] == s.room.prices.build_id
        assert x["llm_call_id"]
    assert decision.payload["cost_usd"] > 0
    for t_ in done.turns:
        assert t_.turn.grounded and not t_.turn.withheld


def test_turn_inputs_are_stored_and_carry_no_stress_score(setup: Setup) -> None:
    s = setup
    happy(s)
    rec = start_and_run(s.room, ProposalRequest(ticker=s.ticker))
    with closing(s.room.connect()) as con:
        stored = store.read(con, s.room.owner_id, rec.proposal.id)
    for t in stored.turns:
        assert t.inputs["build_id"] == s.room.prices.build_id
        assert t.inputs["report_id"] == s.report_id
        text = orjson.dumps(t.inputs).decode().lower()
        assert "stress" not in text  # D9: agents never see a stress score
    for r in s.transport.sent:
        assert "stress" not in orjson.dumps(r["messages"]).decode().lower()


def test_an_invented_number_twice_withholds_the_turn_and_stops(setup: Setup) -> None:
    s = setup
    c = claim(s)
    bad = analyst_answer(s.ticker, c, thesis="Revenue grew 47.3% last year.")
    s.transport.say(AgentRole.ANALYST, bad, bad)
    rec = start_and_run(s.room, ProposalRequest(ticker=s.ticker))
    assert rec.status is DebateStatus.WITHHELD
    assert len(rec.turns) == 1
    turn = rec.turns[0]
    assert turn.turn.withheld and not turn.turn.grounded and turn.turn.output is None
    assert any("47.3%" in r for r in turn.inputs["grounding_reasons"])
    assert not rec.checks and rec.decision is None
    # Nothing in the ledger calls it grounded.
    assert all(e.event_type is not LedgerEventType.DECISION for e in events(s))
    with closing(s.room.connect()) as con:
        g = con.execute("SELECT grounded FROM llm_calls WHERE id = ?", (turn.llm_call_id,))
        assert g.fetchone()[0] == 0
    with pytest.raises(DecisionError):
        decide(s.room, rec.proposal.id, DecisionOutcome.APPROVE, size=0.05)


def test_a_rule_broken_once_is_retried_and_then_grounded(setup: Setup) -> None:
    s = setup
    c = claim(s)
    s.transport.say(AgentRole.ANALYST, analyst_answer(s.ticker, c, cited_claims=["metric.nope"]))
    happy(s)
    rec = start_and_run(s.room, ProposalRequest(ticker=s.ticker))
    assert rec.status is DebateStatus.AWAITING_DECISION
    retry = s.transport.sent[1]["messages"][-1]["content"][0]["text"]
    assert "cited_claims" in retry


def test_a_short_is_blocked_without_asking_a_model(setup: Setup) -> None:
    s = setup
    rec = start_and_run(s.room, ProposalRequest(ticker=s.ticker, direction=Direction.SHORT))
    assert rec.status is DebateStatus.BLOCKED
    assert s.transport.sent == []
    assert rec.decision is not None and rec.decision.decision.actor == store.LIMIT_CHECKER
    assert "short" in (rec.decision.decision.reason or "").lower()


def test_approval_cannot_exceed_the_checked_size(setup: Setup) -> None:
    s = setup
    happy(s)
    rec = start_and_run(s.room, ProposalRequest(ticker=s.ticker))
    with pytest.raises(DecisionError, match="checked size"):
        decide(s.room, rec.proposal.id, DecisionOutcome.APPROVE, size=0.12)
    smaller = decide(s.room, rec.proposal.id, DecisionOutcome.APPROVE, size=0.04)
    assert smaller.decision is not None and smaller.decision.decision.size == pytest.approx(0.04)


def test_the_pm_cannot_size_past_the_checker(setup: Setup) -> None:
    s = setup
    c = claim(s)
    s.transport.say(AgentRole.ANALYST, analyst_answer(s.ticker, c, size=0.30))
    s.transport.say(AgentRole.RISK, risk_answer(0.30, concerns=[]))  # accepts everything
    s.transport.say(AgentRole.PM, pm_answer("approve", 0.30))
    rec = start_and_run(s.room, ProposalRequest(ticker=s.ticker))
    assert [t.turn.agent for t in rec.turns] == [AgentRole.ANALYST, AgentRole.RISK, AgentRole.PM]
    t = terms(rec)
    assert t.pm_size == pytest.approx(t.checked) and t.checked <= single_name_max(s) + 1e-9


def test_the_final_check_runs_on_the_fund_at_decision_time(setup: Setup) -> None:
    s = setup
    happy(s)
    rec = start_and_run(s.room, ProposalRequest(ticker=s.ticker))
    with closing(s.room.connect()) as con:  # the mandate tightens before you decide
        m = mandates.current_mandate(con, s.room.owner_id, s.fund_id)
        tighter = m.limits.model_copy(update={"single_name_max": 0.04})
        mandates.new_version(con, s.room.owner_id, s.fund_id, tighter)
    done = decide(s.room, rec.proposal.id, DecisionOutcome.APPROVE)
    assert done.decision is not None
    d = done.decision.decision
    assert d.outcome is DecisionOutcome.RESIZE and d.size is not None and d.size <= 0.04 + 1e-9
    assert "at decision time" in (d.reason or "")


def test_reject_writes_a_decision_and_no_order(setup: Setup) -> None:
    s = setup
    happy(s)
    rec = start_and_run(s.room, ProposalRequest(ticker=s.ticker))
    done = decide(s.room, rec.proposal.id, DecisionOutcome.REJECT, reason="Not now")
    assert done.status is DebateStatus.DECIDED
    assert all(e.event_type is not LedgerEventType.ORDER for e in events(s))


def test_autonomous_decisions_are_unreachable(setup: Setup) -> None:
    s = setup
    happy(s)
    rec = start_and_run(s.room, ProposalRequest(ticker=s.ticker))
    with pytest.raises(DecisionError, match="WT-35"):
        decide_autonomously(s.room, rec.proposal.id)


def test_a_debate_runs_once(setup: Setup) -> None:
    s = setup
    happy(s)
    rec = open_debate(s.room, ProposalRequest(ticker=s.ticker))
    run_debate(s.room, rec.proposal.id)
    with pytest.raises(store.RoomError, match="already run"):
        run_debate(s.room, rec.proposal.id)


def test_no_report_on_this_build_is_refused(setup: Setup) -> None:
    s = setup
    with pytest.raises(NoReportError):
        open_debate(s.room, ProposalRequest(ticker=s.ticker, report_id="missing"))
