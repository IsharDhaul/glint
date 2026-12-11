"""No action (WT-64, NEBULA.md N3): the analyst's own, and the one code forces below
`abstain.min_p_thesis`. Planted answers on the suite's synthetic build; never real data."""

from contextlib import closing
from typing import Any

import duckdb
import orjson
import pytest

from glint.agents import inputs as ins
from glint.agents import store
from glint.agents.debate import (
    DecisionError,
    abstention,
    decide,
    open_debate,
    run_debate,
    start_and_run,
    terms,
)
from glint.agents.events import FINAL, stream, timeline
from glint.agents.roles import AnalystAnswer, NoActionAnswer
from glint.agents.runner import run
from glint.contracts.config import AbstainConfig, load_agents
from glint.contracts.enums import (
    AgentRole,
    DebateStatus,
    DecisionOutcome,
    KillCriterionKind,
    LedgerEventType,
    NoActionReason,
)
from glint.contracts.room import ProposalRequest
from glint.contracts.screen import Screen
from glint.fund import ledger
from glint.fund.audit import audit
from glint.scorecard import read as scorecard_read
from glint.user.repos import SavedScreens
from tests.agents.conftest import (
    Setup,
    analyst_answer,
    claim,
    happy,
    no_action_answer,
    pm_answer,
    risk_answer,
)

FLOOR = 0.55  # config/agents.yaml `abstain.min_p_thesis`; the test below pins that it is set


def events(s: Setup, *types: LedgerEventType) -> list[Any]:
    with closing(s.room.connect()) as con:
        return ledger.events(con, s.room.owner_id, s.fund_id, types=types or None)


def with_floor(s: Setup, floor: float | None) -> None:
    s.room.config = s.room.config.model_copy(update={"abstain": AbstainConfig(min_p_thesis=floor)})


def test_the_threshold_is_set_in_config(setup: Setup) -> None:
    assert setup.room.config.abstain.min_p_thesis == FLOOR


# --- Forced by code -------------------------------------------------------------------------------


def test_a_low_p_thesis_is_no_action_whatever_the_prose_says(setup: Setup) -> None:
    s = setup
    bullish = analyst_answer(
        s.ticker, claim(s), size=0.10, conviction=0.95, p_thesis=0.54,
        thesis="This is the best idea in the fund and it must be bought now, at full size.",
        case_against="There is no serious case against it.",
    )  # fmt: skip
    s.transport.say(AgentRole.ANALYST, bullish)
    rec = start_and_run(s.room, ProposalRequest(ticker=s.ticker))

    # One turn, then nothing: no limit check, no risk or PM turn, no decision, no order.
    assert rec.status is DebateStatus.NO_ACTION
    assert s.transport.roles_sent() == [AgentRole.ANALYST]
    assert not rec.checks and rec.decision is None
    assert not events(s, LedgerEventType.ORDER, LedgerEventType.DECISION,
                      LedgerEventType.LIMIT_CHECK)  # fmt: skip

    # The turn row keeps the model's own answer, and says code turned it into no action.
    [t] = rec.turns
    assert t.turn.grounded and not t.turn.withheld
    assert t.turn.output is not None
    assert t.turn.output["action"] == "buy" and t.turn.output["size"] == 0.10
    assert t.turn.output["thesis"].startswith("This is the best idea")
    na = t.turn.no_action
    assert na is not None and na.forced and na.reason is NoActionReason.LOW_PROBABILITY
    assert na.min_p_thesis == FLOOR
    assert "54.0%" in (na.explanation or "") and "55.0%" in (na.explanation or "")
    assert t.inputs["abstain"] == {"min_p_thesis": FLOOR}
    assert t.turn.p_thesis == 0.54

    # The ledger: PROPOSAL, then NO_ACTION naming the turn, the reason and the threshold.
    kinds = [e.event_type for e in events(s)]
    assert kinds[-2:] == [LedgerEventType.PROPOSAL, LedgerEventType.NO_ACTION]
    ev = events(s, LedgerEventType.NO_ACTION)[0]
    assert (ev.ref_kind, ev.ref_id) == ("agent_turn", t.id)
    assert ev.session == s.clock.session()
    p = ev.payload
    assert p["proposal_id"] == rec.proposal.id and p["ticker"] == s.ticker and p["cik"] == s.cik
    assert (p["reason"], p["forced"], p["p_thesis"], p["min_p_thesis"]) == (
        "LOW_PROBABILITY", True, 0.54, FLOOR,
    )  # fmt: skip
    [logged] = p["turns"]
    assert logged["turn_id"] == t.id and logged["agent"] == "analyst"
    assert logged["model"] and logged["prompt_version"].startswith("3+rules.")
    assert logged["grounded"] is True and logged["llm_call_id"] == t.llm_call_id
    assert logged["build_id"] == s.room.prices.build_id
    assert p["checks"] == [] and p["cost_usd"] > 0
    with closing(s.room.connect()) as con:
        assert ledger.verify_fund(con, s.room.owner_id, s.fund_id).ok
        assert audit(con, s.room.owner_id, s.fund_id, s.room.prices).ok


def test_the_threshold_itself_is_not_below_it(setup: Setup) -> None:
    s = setup
    c = claim(s)
    s.transport.say(AgentRole.ANALYST, analyst_answer(s.ticker, c, size=0.05, p_thesis=FLOOR))
    s.transport.say(AgentRole.RISK, risk_answer(0.05, concerns=[]))
    s.transport.say(AgentRole.PM, pm_answer("approve", 0.05))
    rec = start_and_run(s.room, ProposalRequest(ticker=s.ticker))
    assert rec.status is DebateStatus.AWAITING_DECISION
    assert all(t.turn.no_action is None for t in rec.turns)
    assert rec.turns[0].inputs["abstain"] == {"min_p_thesis": FLOOR}
    assert not events(s, LedgerEventType.NO_ACTION)


def test_the_threshold_comes_from_config(setup: Setup) -> None:
    s = setup
    with_floor(s, 0.9)
    s.transport.say(AgentRole.ANALYST, analyst_answer(s.ticker, claim(s), p_thesis=0.85))
    rec = start_and_run(s.room, ProposalRequest(ticker=s.ticker))
    assert rec.status is DebateStatus.NO_ACTION
    na = rec.turns[0].turn.no_action
    assert na is not None and na.forced and na.min_p_thesis == 0.9


def test_an_unset_threshold_refuses_the_debate_before_anything_is_written(setup: Setup) -> None:
    s = setup
    with_floor(s, None)
    with pytest.raises(store.RoomError, match=r"abstain\.min_p_thesis"):
        open_debate(s.room, ProposalRequest(ticker=s.ticker))
    assert s.transport.sent == []
    assert not events(s, LedgerEventType.PROPOSAL)


def test_the_model_is_never_shown_the_threshold_s_value(setup: Setup) -> None:
    """The prompt and the answer format say a threshold exists (the reason enum's description
    names the config key); no request carries its value, so an answer can't be tuned to it."""
    s = setup
    with_floor(s, 0.4321)
    happy(s)
    rec = start_and_run(s.room, ProposalRequest(ticker=s.ticker))
    assert len(s.transport.sent) == 4
    for request in s.transport.sent:
        text = orjson.dumps(request).decode()
        assert "0.4321" not in text and "43.2%" not in text
    for t in rec.turns:  # the stored record does carry it, beside the inputs, never in them
        assert "0.4321" not in orjson.dumps(t.inputs["inputs"]).decode()
    assert rec.turns[0].inputs["abstain"] == {"min_p_thesis": 0.4321}


def test_a_revision_below_the_threshold_goes_on_to_the_pm(setup: Setup) -> None:
    """The threshold applies to the first proposal only (decided 2026-12-11, WT-64's option 3):
    a revision the risk manager talked down goes on to the PM and your decision, its p_thesis
    shown, and its row says no threshold was compared with it."""
    s = setup
    c = claim(s)
    s.transport.say(AgentRole.ANALYST, analyst_answer(s.ticker, c, size=0.30, p_thesis=0.7))
    s.transport.say(AgentRole.RISK, risk_answer(0.06))
    s.transport.say(AgentRole.ANALYST, analyst_answer(s.ticker, c, size=0.06, p_thesis=0.5))
    s.transport.say(AgentRole.PM, pm_answer("approve", 0.06))
    rec = start_and_run(s.room, ProposalRequest(ticker=s.ticker))
    assert rec.status is DebateStatus.AWAITING_DECISION
    assert s.transport.roles_sent() == [
        AgentRole.ANALYST, AgentRole.RISK, AgentRole.ANALYST, AgentRole.PM,
    ]  # fmt: skip
    assert all(t.turn.no_action is None for t in rec.turns)
    first, _risk, revised, _pm = rec.turns
    assert first.inputs["abstain"] == {"min_p_thesis": FLOOR}  # compared
    assert revised.inputs["abstain"] == {"min_p_thesis": None}  # not compared
    assert revised.turn.p_thesis == 0.5
    assert [c.check.stage.value for c in rec.checks] == ["proposal", "revision"]
    assert not events(s, LedgerEventType.NO_ACTION)
    # The PM is shown the revision's p_thesis as the analyst's estimate; never the threshold.
    pm_sent = orjson.dumps(s.transport.sent[-1]).decode()
    assert "0.55" not in pm_sent and "55.0%" not in pm_sent
    assert terms(rec).pm_size == pytest.approx(0.06)


def test_the_analyst_s_own_no_action_at_the_revision_names_no_threshold(setup: Setup) -> None:
    s = setup
    c = claim(s)
    s.transport.say(AgentRole.ANALYST, analyst_answer(s.ticker, c, size=0.30, p_thesis=0.7))
    s.transport.say(AgentRole.RISK, risk_answer(0.06))
    s.transport.say_no_action(no_action_answer(s.ticker, [c]))
    rec = start_and_run(s.room, ProposalRequest(ticker=s.ticker))
    assert rec.status is DebateStatus.NO_ACTION
    assert [t.turn.no_action is not None for t in rec.turns] == [False, False, True]
    na = rec.turns[-1].turn.no_action
    assert na is not None and not na.forced and na.min_p_thesis is None
    assert rec.turns[-1].inputs["abstain"] == {"min_p_thesis": None}
    assert len(rec.checks) == 1  # the proposal's check; none on the revision
    ev = events(s, LedgerEventType.NO_ACTION)[0]
    assert [x["agent"] for x in ev.payload["turns"]] == ["analyst", "risk", "analyst"]
    assert ev.payload["min_p_thesis"] is None and len(ev.payload["checks"]) == 1


def test_abstention_is_a_pure_rule() -> None:
    cfg = load_agents().model_copy(update={"abstain": AbstainConfig(min_p_thesis=0.6)})
    base = analyst_answer("SYNA", "metric.roic")
    assert abstention(AnalystAnswer.model_validate({**base, "p_thesis": 0.6}), cfg) is None
    assert abstention(AnalystAnswer.model_validate({**base, "p_thesis": 0.99}), cfg) is None
    low = abstention(AnalystAnswer.model_validate({**base, "p_thesis": 0.59}), cfg)
    assert low is not None and low["forced"] is True and low["min_p_thesis"] == 0.6
    own = abstention(NoActionAnswer.model_validate(no_action_answer("SYNA", [])), cfg)
    assert own is not None and own["forced"] is False and own["min_p_thesis"] is None
    # A revision isn't compared with the threshold (decided 2026-12-11): it goes on.
    revised = AnalystAnswer.model_validate({**base, "p_thesis": 0.01})
    assert abstention(revised, cfg, revision=True) is None
    own = abstention(
        NoActionAnswer.model_validate(no_action_answer("SYNA", [])), cfg, revision=True
    )
    assert own is not None and own["forced"] is False


def test_the_revision_rule_does_not_read_the_threshold() -> None:
    """The value is read where it is compared (principle 8): a revision never reads it."""
    unset = load_agents().model_copy(update={"abstain": AbstainConfig(min_p_thesis=None)})
    base = analyst_answer("SYNA", "metric.roic")
    assert (
        abstention(AnalystAnswer.model_validate({**base, "p_thesis": 0.3}), unset, revision=True)
        is None
    )
    with pytest.raises(store.RoomError, match=r"abstain\.min_p_thesis"):
        abstention(AnalystAnswer.model_validate({**base, "p_thesis": 0.3}), unset)


def test_a_revision_with_no_probability_is_refused() -> None:
    """Code can't compare what isn't there: a revision with no p_thesis does not trade, and its
    record names no threshold, since none applies to a revision."""
    cfg = load_agents()
    bare = AnalystAnswer.model_validate({**analyst_answer("SYNA", "metric.roic"), "p_thesis": None})
    forced = abstention(bare, cfg, revision=True)
    assert forced is not None and forced["forced"] is True
    assert forced["reason"] == "LOW_PROBABILITY" and forced["min_p_thesis"] is None
    assert "no p_thesis" in forced["explanation"] and "revision" in forced["explanation"]


def test_a_proposal_with_no_probability_does_not_trade() -> None:
    """Fail closed (review): inside a debate the schema requires `p_thesis`, so this can't be
    reached there; a proposal that arrives without one by any other path is no action."""
    cfg = load_agents().model_copy(update={"abstain": AbstainConfig(min_p_thesis=0.0)})
    bare = AnalystAnswer.model_validate({**analyst_answer("SYNA", "metric.roic"), "p_thesis": None})
    forced = abstention(bare, cfg)  # even with the rule off: nothing to compare is not a pass
    assert forced is not None and forced["forced"] is True
    assert forced["reason"] == "LOW_PROBABILITY" and "no p_thesis" in forced["explanation"]


# --- The analyst's own ------------------------------------------------------------------------------


@pytest.mark.parametrize("reason", list(NoActionReason))
def test_the_analyst_may_answer_no_action(setup: Setup, reason: NoActionReason) -> None:
    s = setup
    answer = no_action_answer(
        s.ticker, [claim(s)], reason=reason.value,
        p_thesis=0.3 if reason is NoActionReason.LOW_PROBABILITY else None,
    )  # fmt: skip
    s.transport.say_no_action(answer)
    rec = start_and_run(s.room, ProposalRequest(ticker=s.ticker))
    assert rec.status is DebateStatus.NO_ACTION
    assert s.transport.roles_sent() == [AgentRole.ANALYST]
    [t] = rec.turns
    assert t.turn.grounded and t.turn.output == answer
    na = t.turn.no_action
    assert na is not None and not na.forced and na.reason is reason
    assert na.explanation == answer["explanation"] and na.min_p_thesis is None
    assert t.turn.upside is None and t.turn.downside is None and t.turn.kill_criteria is None
    assert t.turn.key_unknowns is not None and len(t.turn.key_unknowns) == 1
    ev = events(s, LedgerEventType.NO_ACTION)[0]
    assert (ev.payload["reason"], ev.payload["forced"]) == (reason.value, False)
    assert ev.payload["p_thesis"] == answer["p_thesis"]
    assert not rec.checks and rec.decision is None


def test_no_action_can_not_be_decided(setup: Setup) -> None:
    s = setup
    s.transport.say_no_action(no_action_answer(s.ticker, [claim(s)]))
    rec = start_and_run(s.room, ProposalRequest(ticker=s.ticker))
    with pytest.raises(DecisionError, match="no_action"):
        decide(s.room, rec.proposal.id, DecisionOutcome.APPROVE, size=0.05)
    with pytest.raises(DecisionError):
        terms(rec)
    with pytest.raises(store.RoomError, match="already run"):
        run_debate(s.room, rec.proposal.id)


def test_a_no_action_with_an_invented_number_is_withheld(setup: Setup) -> None:
    s = setup
    bad = no_action_answer(
        s.ticker, [claim(s)], explanation="Revenue fell 47.3% and the data stops there."
    )
    s.transport.say_no_action(bad)
    s.transport.say_no_action(bad)
    rec = start_and_run(s.room, ProposalRequest(ticker=s.ticker))
    assert rec.status is DebateStatus.WITHHELD
    [t] = rec.turns
    assert t.turn.withheld and t.turn.output is None and t.turn.no_action is None
    assert any("47.3%" in r for r in t.inputs["grounding_reasons"])
    assert not events(s, LedgerEventType.NO_ACTION)


def test_a_no_action_must_fit_the_debate(setup: Setup) -> None:
    s = setup
    s.transport.say_no_action(no_action_answer("OTHR", [claim(s)]))
    s.transport.say_no_action(no_action_answer(s.ticker, ["metric.invented"]))
    rec = start_and_run(s.room, ProposalRequest(ticker=s.ticker))
    assert rec.status is DebateStatus.WITHHELD
    retry = s.transport.sent[1]["messages"][-1]["content"][0]["text"]
    assert "ticker must be" in retry


def test_the_stream_ends_on_no_action(setup: Setup) -> None:
    s = setup
    s.transport.say_no_action(no_action_answer(s.ticker, [claim(s)]))
    rec = start_and_run(s.room, ProposalRequest(ticker=s.ticker))
    assert DebateStatus.NO_ACTION in FINAL

    def read() -> store.DebateRecord:
        with closing(s.room.connect()) as con:
            return store.read(con, s.room.owner_id, rec.proposal.id)

    chunks = list(stream(read, poll=0, timeout=3, sleep=lambda _: None, monotonic=lambda: 0.0))
    kinds = [c.split("\n", 1)[0].removeprefix("event: ") for c in chunks]
    assert kinds == ["turn", "status"] and '"no_action"' in chunks[-1]
    [(_, ev)] = timeline(rec)
    assert ev.turn is not None and ev.turn.no_action is not None


# --- What later debates and the run see -----------------------------------------------------------


def test_an_earlier_no_action_is_in_the_next_debate_s_history_without_its_prose(
    setup: Setup,
) -> None:
    s = setup
    c = claim(s)
    s.transport.say_no_action(
        no_action_answer(s.ticker, [c], reason="MISSING_DATA", explanation="A secret sentence.")
    )
    start_and_run(s.room, ProposalRequest(ticker=s.ticker))
    s.transport.say(AgentRole.ANALYST, analyst_answer(s.ticker, c, p_thesis=0.2))
    start_and_run(s.room, ProposalRequest(ticker=s.ticker))

    with closing(s.room.connect()) as con:
        hist = ins.history(con, s.room.owner_id, s.fund_id, s.cik)
    assert [h["outcome"] for h in hist] == ["no action", "no action"]
    assert [(h["reason"], h["by"]) for h in hist] == [
        ("MISSING_DATA", ins.NO_ACTION_BY_ANALYST),
        ("LOW_PROBABILITY", ins.NO_ACTION_BY_CODE),
    ]
    assert all(h["session"] == s.clock.session().isoformat() for h in hist)
    # The second debate's analyst read the first no action: its code, not its words (N5), and
    # no probability or threshold.
    second = orjson.dumps(s.transport.sent[1]["messages"]).decode()
    assert "MISSING_DATA" in second and "A secret sentence." not in second
    assert "p_thesis" not in orjson.dumps(hist).decode()


def test_the_run_goes_on_after_a_no_action(setup: Setup, cur: duckdb.DuckDBPyConnection) -> None:
    s = setup
    with closing(s.room.connect()) as con:
        SavedScreens(con, s.room.owner_id).create(
            "Everything", Screen(name="Everything", limit=60).model_dump(mode="json")
        )
    s.transport.say_no_action(no_action_answer(s.ticker, [claim(s)]))
    result = run(s.room, cur)
    assert [d.status for d in result.debates] == [DebateStatus.NO_ACTION]
    assert result.stopped is None  # not a budget stop: the run went on to the other candidates
    again = run(s.room, cur)  # a no action counts as today's debate on the name
    assert dict(again.skipped)[s.ticker] == "already debated this session"


# --- The typed fields on a proposal ---------------------------------------------------------------


def test_a_proposal_s_turn_carries_the_decision_fields(setup: Setup) -> None:
    s = setup
    happy(s)
    rec = start_and_run(s.room, ProposalRequest(ticker=s.ticker))
    first = rec.turns[0].turn
    assert (first.p_thesis, first.upside, first.downside) == (0.62, 0.3, -0.2)
    assert first.kill_criteria is not None
    assert [(k.kind, k.trigger, k.condition) for k in first.kill_criteria] == [
        (KillCriterionKind.EXIT_TRIGGER, "stop_loss:-0.15", None),
        (KillCriterionKind.FILING_CONDITION, None, "Free cash flow turns negative."),
    ]
    assert first.key_unknowns is not None
    assert first.key_unknowns[0].resolved_by == "The next annual report."
    assert first.no_action is None
    for t in rec.turns:
        if t.turn.agent is not AgentRole.ANALYST:  # only the analyst gives them
            assert t.turn.p_thesis is None and t.turn.kill_criteria is None

    # Risk and the PM read them as the page shows them, labelled as the analyst's choices.
    risk_request = orjson.dumps(s.transport.sent[1]["messages"]).decode()
    assert "62.0%" in risk_request and "30.0%" in risk_request and "−20.0%" in risk_request
    assert "the analyst's choices, not facts" in risk_request
    assert "a stop-loss at −15.0% since the fill" in risk_request
    assert "Free cash flow turns negative." in risk_request


def test_a_turn_stored_before_the_fields_still_reads(setup: Setup) -> None:
    """A v2 proposal (no decision fields) in the database: null fields, same status, same terms."""
    s = setup
    happy(s)
    rec = start_and_run(s.room, ProposalRequest(ticker=s.ticker))
    old = {
        k: v
        for k, v in (rec.turns[0].turn.output or {}).items()
        if k not in ("whats_new", "valuation", "case_against", "p_thesis", "upside", "downside",
                     "kill_criteria", "key_unknowns")
    }  # fmt: skip
    fields = store.decision_fields(AgentRole.ANALYST, old, {"build_id": "b"})
    assert fields == {"p_thesis": None, "upside": None, "downside": None}
    assert AnalystAnswer.model_validate(old).p_thesis is None  # outside a debate: static rules
    # An output this code can't parse at all keeps its raw form and gets no typed fields.
    assert store.decision_fields(AgentRole.ANALYST, {"action": "buy"}, {}) == {}
    assert store.decision_fields(AgentRole.RISK, {"max_size": 0.05}, {}) == {}
    assert store.decision_fields(AgentRole.ANALYST, None, {}) == {}


# --- Grounding: the new numbers are the answer's own fields, and nothing else is invented ------


def test_prose_may_quote_the_answer_s_own_probability_upside_and_downside(setup: Setup) -> None:
    """`p_thesis`, `upside` and `downside` are number fields, so grounding takes them as the
    answer's own choices: prose that quotes them as the fields hold them passes."""
    s = setup
    c = claim(s)
    quoting = analyst_answer(
        s.ticker, c, size=0.05, p_thesis=0.62, upside=0.31, downside=-0.22,
        thesis="I put the probability at 0.62, with 0.31 on the upside against -0.22.",
    )  # fmt: skip
    s.transport.say(AgentRole.ANALYST, quoting)
    s.transport.say(AgentRole.RISK, risk_answer(0.05, concerns=[]))
    s.transport.say(AgentRole.PM, pm_answer("approve", 0.05))
    rec = start_and_run(s.room, ProposalRequest(ticker=s.ticker))
    assert rec.status is DebateStatus.AWAITING_DECISION
    assert len(s.transport.sent) == 3  # grounded first time: nothing was sent back
    assert rec.turns[0].turn.grounded


@pytest.mark.parametrize(
    "field", ["whats_new", "thesis", "valuation", "case_against", "kill", "unknown"]
)
def test_a_planted_number_in_any_new_prose_field_is_rejected(setup: Setup, field: str) -> None:
    """A figure that is in neither the inputs nor the answer's number fields is invented,
    wherever it is written: the turn is withheld and the debate stops (principle 10)."""
    s = setup
    planted = "Margins will reach 61.7% next year."
    changes: dict[str, Any] = {field: planted}
    if field == "kill":
        changes = {"kill_criteria": [{"exit_trigger": None, "filing_condition": planted}]}
    if field == "unknown":
        changes = {"key_unknowns": [{"question": planted, "resolved_by": "The next 10-K."}]}
    bad = analyst_answer(s.ticker, claim(s), **changes)
    s.transport.say(AgentRole.ANALYST, bad, bad)
    rec = start_and_run(s.room, ProposalRequest(ticker=s.ticker))
    assert rec.status is DebateStatus.WITHHELD
    [t] = rec.turns
    assert t.turn.withheld and t.turn.output is None
    assert t.turn.p_thesis is None and t.turn.kill_criteria is None  # nothing shown, nothing typed
    assert any("61.7%" in r for r in t.inputs["grounding_reasons"])
    assert "61.7" not in orjson.dumps([x.turn.model_dump(mode="json") for x in rec.turns]).decode()


def test_the_probability_as_a_percentage_is_not_the_field(setup: Setup) -> None:
    """The field holds 0.62; "62%" in the analyst's own prose is a different figure to grounding,
    which is why the prompt keeps the analyst's choices out of its prose. Later turns read
    "62.0%" in their inputs and may quote that."""
    s = setup
    c = claim(s)
    bad = analyst_answer(s.ticker, c, p_thesis=0.62, thesis="The thesis has a 62% chance.")
    s.transport.say(AgentRole.ANALYST, bad, bad)
    rec = start_and_run(s.room, ProposalRequest(ticker=s.ticker))
    assert rec.status is DebateStatus.WITHHELD

    s.transport.say(AgentRole.ANALYST, analyst_answer(s.ticker, c, size=0.05, p_thesis=0.62))
    s.transport.say(
        AgentRole.RISK,
        risk_answer(0.05, concerns=["A probability of 62.0% leans on one good year."]),
    )
    s.transport.say(AgentRole.PM, pm_answer("approve", 0.05))
    again = start_and_run(s.room, ProposalRequest(ticker=s.ticker))
    assert again.status is DebateStatus.AWAITING_DECISION and len(again.turns) == 3


# --- From the review (§8.8) -----------------------------------------------------------------------


def test_the_history_keeps_decisions_and_no_actions_in_the_ledger_s_order(setup: Setup) -> None:
    """A no action, then a decided debate, then another no action on the same company: the
    history lists them as the ledger does, whatever their stamps."""
    s = setup
    c = claim(s)
    s.transport.say_no_action(no_action_answer(s.ticker, [c], reason="STALE_DATA"))
    start_and_run(s.room, ProposalRequest(ticker=s.ticker))
    s.transport.say(AgentRole.ANALYST, analyst_answer(s.ticker, c, size=0.05))
    s.transport.say(AgentRole.RISK, risk_answer(0.05, concerns=[]))
    s.transport.say(AgentRole.PM, pm_answer("approve", 0.05))
    decided = start_and_run(s.room, ProposalRequest(ticker=s.ticker))
    decide(s.room, decided.proposal.id, DecisionOutcome.REJECT, reason="Not now")
    s.transport.say(AgentRole.ANALYST, analyst_answer(s.ticker, c, p_thesis=0.1))
    start_and_run(s.room, ProposalRequest(ticker=s.ticker))

    with closing(s.room.connect()) as con:
        hist = ins.history(con, s.room.owner_id, s.fund_id, s.cik)
    assert [h["outcome"] for h in hist] == ["no action", "reject", "no action"]
    assert [h.get("reason") for h in hist] == ["STALE_DATA", None, "LOW_PROBABILITY"]
    seqs = [e.seq for e in events(s, LedgerEventType.NO_ACTION, LedgerEventType.DECISION)]
    assert seqs == sorted(seqs) and len(seqs) == 3


def test_a_debate_stored_before_the_fields_can_still_be_decided(setup: Setup) -> None:
    """A debate from before WT-64, awaiting a decision: its analyst turns have no decision
    fields and no `abstain` record. It reads with null fields, keeps its status and terms, and
    an approval places the order."""
    s = setup
    happy(s)
    new = start_and_run(s.room, ProposalRequest(ticker=s.ticker))
    added = ("whats_new", "valuation", "case_against", "p_thesis", "upside", "downside",
             "kill_criteria", "key_unknowns")  # fmt: skip
    owner = s.room.owner_id
    with closing(s.room.connect()) as con, ledger.transaction(con):
        old_id = store.insert_proposal(
            con, owner, fund_id=s.fund_id, ticker=s.ticker, cik=s.cik,
            action=new.proposal.action, direction=new.proposal.direction, size=0.0,
            report_id=s.report_id,
        )  # fmt: skip
        for t in new.turns:
            output = {k: v for k, v in (t.turn.output or {}).items() if k not in added}
            inputs = {k: v for k, v in t.inputs.items() if k not in ("abstain", "no_action")}
            store.insert_turn(
                con, owner, proposal_id=old_id, order=t.turn.order, agent=t.turn.agent,
                model=t.turn.model, prompt_version="2+rules.2", inputs=inputs, output=output,
                llm_call_id=t.llm_call_id,
            )  # fmt: skip
        con.execute(
            "INSERT INTO limit_checks (id, owner_id, proposal_id, stage, mandate_version,"
            " inputs_json, results_json, passed, max_size, created_at)"
            " SELECT 'old-' || id, owner_id, ?, stage, mandate_version, inputs_json,"
            " results_json, passed, max_size, created_at FROM limit_checks WHERE proposal_id = ?",
            (old_id, new.proposal.id),
        )
        old = store.read(con, owner, old_id)

    assert old.status is DebateStatus.AWAITING_DECISION
    for t in old.turns:
        assert t.turn.p_thesis is None and t.turn.upside is None and t.turn.downside is None
        assert t.turn.kill_criteria is None and t.turn.key_unknowns is None
        assert t.turn.no_action is None and t.turn.output is not None
    assert terms(old) == terms(new)
    done = decide(s.room, old_id, DecisionOutcome.APPROVE, reason="An old debate, decided now")
    assert done.status is DebateStatus.DECIDED and done.decision is not None
    assert done.decision.decision.size == pytest.approx(0.06)
    orders = events(s, LedgerEventType.ORDER)
    assert len(orders) == 1 and orders[0].payload["ticker"] == s.ticker


def test_a_kill_criterion_s_trigger_is_the_analyst_s_even_when_the_pm_sets_its_own(
    setup: Setup,
) -> None:
    """The decision's exit triggers are the PM's when it gives any, so the analyst's kill
    criterion may name a trigger the decision doesn't keep. The turn still shows the analyst's;
    what code evaluates is the decision's list (the contract and the CLI say so)."""
    s = setup
    c = claim(s)
    s.transport.say(AgentRole.ANALYST, analyst_answer(s.ticker, c, size=0.05))
    s.transport.say(AgentRole.RISK, risk_answer(0.05, concerns=[]))
    s.transport.say(
        AgentRole.PM,
        pm_answer("approve", 0.05, exit_triggers=[{"kind": "take_profit", "threshold": 0.3}]),
    )
    rec = start_and_run(s.room, ProposalRequest(ticker=s.ticker))
    kill = rec.turns[0].turn.kill_criteria
    assert kill is not None and kill[0].trigger == "stop_loss:-0.15"
    assert terms(rec).exit_triggers == ["take_profit:0.3"]  # no stop-loss: the PM replaced it
    done = decide(s.room, rec.proposal.id, DecisionOutcome.APPROVE)
    assert done.decision is not None
    assert done.decision.decision.exit_triggers == ["take_profit:0.3"]


def test_the_scorecard_counts_a_no_action_as_one_not_as_running(setup: Setup) -> None:
    """WT-63's scorecard derives each debate's status from the same rows as the room; its
    contract says the count gains `no_action` once WT-64 lands. Both kinds are counted, and a
    forced one keeps the probability the analyst gave."""
    s = setup
    c = claim(s)
    s.transport.say_no_action(no_action_answer(s.ticker, [c]))
    start_and_run(s.room, ProposalRequest(ticker=s.ticker))
    s.transport.say(AgentRole.ANALYST, analyst_answer(s.ticker, c, p_thesis=0.3))
    start_and_run(s.room, ProposalRequest(ticker=s.ticker))
    happy(s)
    start_and_run(s.room, ProposalRequest(ticker=s.ticker))

    with closing(s.room.connect()) as con:
        rows = scorecard_read.debates(con, s.room.owner_id, s.fund_id)
        mine = [store.read(con, s.room.owner_id, r.proposal_id).status.value for r in rows]
    assert [r.status for r in rows] == ["no_action", "no_action", "awaiting_decision"]
    assert [r.status for r in rows] == mine  # the room and the scorecard agree
    assert [r.p_thesis for r in rows[:2]] == [None, 0.3]
    assert not any(r.decided for r in rows) and all(r.decision_id is None for r in rows)
