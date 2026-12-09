"""Roles and answer schemas (WT-33 step 1): static rules, debate rules, prompts."""

import json

import pytest
from pydantic import ValidationError

from glint.agents.inputs import trigger_words
from glint.agents.roles import (
    ANSWERS,
    DECISION_FIELDS,
    NO_ACTION_REASONS,
    PURPOSES,
    SCHEMAS,
    AnalystAnswer,
    AnalystTurn,
    ExitTrigger,
    NoActionAnswer,
    PmAnswer,
    PmTurn,
    RiskAnswer,
    RiskTurn,
    TurnRules,
    is_no_action,
    load_role_prompt,
    request_role,
    room_answer,
    room_no_action,
    stored_answer,
    turn_rules,
)
from glint.contracts.config import load_agents, load_llm
from glint.contracts.enums import AgentRole, NoActionReason, TradeAction
from glint.llm.client import build_request
from glint.llm.transport import output_schema

RULES = TurnRules(
    ticker="SYNA",
    claim_keys=frozenset({"metric.roic", "line.revenue.ttm"}),
    review_horizons=(30, 90),
    current_weight=0.0,
)


def analyst(**changes: object) -> dict[str, object]:
    base: dict[str, object] = {
        "action": "buy",
        "ticker": "SYNA",
        "size": 0.05,
        "thesis": "Returns on capital are high.",
        "variant_view": "The market reads the margin as peak.",
        "cited_claims": ["metric.roic"],
        "exit_triggers": [{"kind": "stop_loss", "threshold": -0.15}],
        "review_horizon_days": 90,
        "conviction": 0.6,
        "whats_new": "Revenue grew on the year before.",
        "valuation": "The price asks for the growth already in the figures.",
        "case_against": "The margin may be cyclical.",
        "p_thesis": 0.62,
        "upside": 0.3,
        "downside": -0.2,
        "kill_criteria": [
            {"exit_trigger": "stop_loss", "filing_condition": None},
            {"exit_trigger": None, "filing_condition": "Free cash flow turns negative."},
        ],
        "key_unknowns": [
            {"question": "Does the margin hold?", "resolved_by": "The next annual report."}
        ],
    }
    return {**base, **changes}


def no_action(**changes: object) -> dict[str, object]:
    base: dict[str, object] = {
        "ticker": "SYNA",
        "whats_new": "Nothing is new.",
        "explanation": "The cash flow figures are missing.",
        "reason": "MISSING_DATA",
        "cited_claims": [],
        "p_thesis": None,
        "key_unknowns": [],
    }
    return {**base, **changes}


OLD_FIELDS = ("action", "ticker", "size", "thesis", "variant_view", "cited_claims",
              "exit_triggers", "review_horizon_days", "conviction")  # fmt: skip
"""A proposal as WT-33 and WT-54 stored it, before the decision fields."""


def test_a_good_proposal_passes_the_debate_rules() -> None:
    with turn_rules(RULES):
        a = AnalystAnswer.model_validate(analyst())
    assert a.exit_triggers[0].grammar() == "stop_loss:-0.15"


@pytest.mark.parametrize(
    ("changes", "why"),
    [
        ({"ticker": "OTHR"}, "ticker must be SYNA"),
        ({"cited_claims": ["metric.invented"]}, "aren't in `claims`"),
        ({"review_horizon_days": 45}, "must be one of 30, 90"),
        ({"action": "add"}, "add needs a holding"),
        ({"action": "sell", "size": 0.0}, "sell needs a holding"),
        ({"size": 0.0}, "buy is for a name"),
    ],
)
def test_debate_rules_reject(changes: dict[str, object], why: str) -> None:
    with turn_rules(RULES), pytest.raises(ValidationError, match=why):
        AnalystAnswer.model_validate(analyst(**changes))


def test_debate_rules_apply_only_inside_a_debate() -> None:
    AnalystAnswer.model_validate(analyst(ticker="OTHR", cited_claims=["x"]))


# --- The decision fields (WT-64) -------------------------------------------------------------------


@pytest.mark.parametrize(
    ("changes", "why"),
    [
        ({"p_thesis": 1.2}, "less than or equal to 1"),
        ({"p_thesis": -0.1}, "greater than or equal to 0"),
        ({"upside": 0.0}, "upside must be above zero"),
        ({"upside": -0.1}, "upside must be above zero"),
        ({"downside": 0.0}, "downside must be between -1 and 0"),
        ({"downside": 0.2}, "downside must be between -1 and 0"),
        ({"downside": -1.0}, "downside must be between -1 and 0"),
        ({"kill_criteria": []}, "at least 1 item"),
        ({"kill_criteria": [{"exit_trigger": None, "filing_condition": f"c{i}"}
                            for i in range(4)]}, "at most 3 items"),
        ({"kill_criteria": [{"exit_trigger": None, "filing_condition": None}]}, "fill exactly one"),
        ({"kill_criteria": [{"exit_trigger": "stop_loss", "filing_condition": "Both."}]},
         "fill exactly one"),
        ({"kill_criteria": [{"exit_trigger": None, "filing_condition": "  "}]}, "needs words"),
        ({"kill_criteria": [{"exit_trigger": "take_profit", "filing_condition": None}]},
         "exit triggers you didn't give"),
        ({"kill_criteria": [{"exit_trigger": "stop_loss", "filing_condition": None}] * 2},
         "at most one kill criterion"),
        ({"key_unknowns": [{"question": f"q{i}", "resolved_by": "r"} for i in range(4)]},
         "at most 3 items"),
        ({"key_unknowns": [{"question": "", "resolved_by": "r"}]}, "at least 1 character"),
    ],
)  # fmt: skip
def test_decision_fields_are_checked(changes: dict[str, object], why: str) -> None:
    with turn_rules(RULES), pytest.raises(ValidationError, match=why):
        AnalystAnswer.model_validate(analyst(**changes))
    with pytest.raises(ValidationError, match=why):  # static rules: outside a debate too
        AnalystAnswer.model_validate(analyst(**changes))


def test_a_proposal_may_have_no_key_unknowns_but_must_say_so() -> None:
    with turn_rules(RULES):
        assert AnalystAnswer.model_validate(analyst(key_unknowns=[])).key_unknowns == []
        with pytest.raises(ValidationError, match="needs every decision field"):
            AnalystAnswer.model_validate(analyst(key_unknowns=None))


@pytest.mark.parametrize("field", DECISION_FIELDS)
def test_inside_a_debate_a_proposal_needs_every_decision_field(field: str) -> None:
    with turn_rules(RULES), pytest.raises(ValidationError, match=field):
        AnalystAnswer.model_validate(analyst(**{field: None}))


def test_a_proposal_stored_before_the_fields_still_reads() -> None:
    """Old rows: outside a debate the decision fields may be missing, and read null."""
    old = {k: analyst()[k] for k in OLD_FIELDS}
    a = stored_answer(AgentRole.ANALYST, old)
    assert isinstance(a, AnalystAnswer)
    assert all(getattr(a, f) is None for f in DECISION_FIELDS)
    with turn_rules(RULES):  # a stored answer isn't checked against whatever debate is running
        assert isinstance(stored_answer(AgentRole.ANALYST, {**old, "ticker": "OTHR"}),
                          AnalystAnswer)  # fmt: skip


def test_the_proposal_s_prose_comes_before_its_numbers() -> None:
    """The model writes fields in schema order: reasons first, then the answer (brief step 4)."""
    order = list(AnalystAnswer.model_fields)
    prose = ["whats_new", "thesis", "variant_view", "valuation", "case_against"]
    assert [f for f in order if f in prose] == prose
    first_number = min(order.index(f) for f in ("action", "size", "p_thesis", "conviction"))
    assert max(order.index(f) for f in prose) < first_number


def test_no_action_is_an_answer_of_its_own() -> None:
    with turn_rules(RULES):
        a = NoActionAnswer.model_validate(no_action())
        assert a.reason is NoActionReason.MISSING_DATA and a.p_thesis is None
        NoActionAnswer.model_validate(no_action(reason="LOW_PROBABILITY", p_thesis=0.3))
        for changes, why in [
            ({"reason": "LOW_PROBABILITY"}, "LOW_PROBABILITY needs your p_thesis"),
            ({"reason": "BORED"}, "Input should be"),
            ({"ticker": "OTHR"}, "ticker must be SYNA"),
            ({"cited_claims": ["metric.invented"]}, "aren't in `claims`"),
            ({"explanation": ""}, "at least 1 character"),
            ({"p_thesis": 1.5}, "less than or equal to 1"),
            ({"key_unknowns": [{"question": f"q{i}", "resolved_by": "r"} for i in range(4)]},
             "at most 3 items"),
        ]:  # fmt: skip
            with pytest.raises(ValidationError, match=why):
                NoActionAnswer.model_validate(no_action(**changes))
    assert isinstance(stored_answer(AgentRole.ANALYST, no_action()), NoActionAnswer)
    assert is_no_action(no_action()) and not is_no_action(analyst())


def test_every_reason_code_has_a_meaning_and_is_in_the_prompt() -> None:
    assert set(NO_ACTION_REASONS) == set(NoActionReason)
    system = load_role_prompt(AgentRole.ANALYST).system
    for code in NoActionReason:
        assert f"**{code.value}**" in system


def test_actions_fit_a_holding() -> None:
    held = TurnRules("SYNA", RULES.claim_keys, (30, 90), current_weight=0.08)
    with turn_rules(held):
        assert AnalystAnswer.model_validate(analyst(action="trim", size=0.04)).size == 0.04
        assert AnalystAnswer.model_validate(analyst(action="add", size=0.10)).action is (
            TradeAction.ADD
        )
        AnalystAnswer.model_validate(analyst(action="sell", size=0.0))
        with pytest.raises(ValidationError, match="buy is for a name"):
            AnalystAnswer.model_validate(analyst(action="buy", size=0.10))
        with pytest.raises(ValidationError, match="trim needs"):
            AnalystAnswer.model_validate(analyst(action="trim", size=0.09))


@pytest.mark.parametrize(
    ("kind", "threshold"),
    [("stop_loss", 0.1), ("stop_loss", -1.5), ("lag_spy", 0.0), ("take_profit", -0.2)],
)
def test_trigger_signs_fit_their_kind(kind: str, threshold: float) -> None:
    with pytest.raises(ValidationError):
        ExitTrigger.model_validate({"kind": kind, "threshold": threshold})


def test_one_trigger_per_kind_and_a_trade_needs_one() -> None:
    twice = [{"kind": "stop_loss", "threshold": -0.1}, {"kind": "stop_loss", "threshold": -0.2}]
    with pytest.raises(ValidationError, match="at most once"):
        AnalystAnswer.model_validate(analyst(exit_triggers=twice))
    with pytest.raises(ValidationError, match="need at least one exit trigger"):
        PmAnswer.model_validate({"outcome": "approve", "size": 0.04, "exit_triggers": [],
                                 "reasons": "r"})  # fmt: skip
    PmAnswer.model_validate({"outcome": "reject", "size": 0.0, "exit_triggers": [], "reasons": "r"})


def test_sizes_are_fractions() -> None:
    with pytest.raises(ValidationError):
        RiskAnswer.model_validate({"concerns": [], "max_size": 5, "reasons": "five percent"})


def test_every_role_has_a_prompt_a_schema_and_a_token_budget() -> None:
    max_tokens = load_llm().max_tokens
    for role in AgentRole:
        prompt = load_role_prompt(role)
        assert prompt.name == "agent_room"
        assert prompt.version.startswith("3+rules.")
        assert "paper" in prompt.system
        assert role in SCHEMAS and role in ANSWERS
        assert max_tokens[PURPOSES[role]] > 0


# --- One format and one prompt for every role (WT-54: cross-role prompt caching) ----------------


def test_every_role_sends_the_same_prompt_and_answer_format() -> None:
    """The cached prefix is system prompt + answer format + digest; a difference in either of
    the first two between roles would split the cache by role, as it did in WT-33."""
    prompts = {load_role_prompt(r).system for r in AgentRole}
    formats = {json.dumps(output_schema(SCHEMAS[r]), sort_keys=True) for r in AgentRole}
    assert len(prompts) == 1 and len(formats) == 1
    for role in AgentRole:
        assert f"## {ROLE_HEADINGS[role]}" in next(iter(prompts))


ROLE_HEADINGS = {AgentRole.ANALYST: "Analyst", AgentRole.RISK: "Risk manager",
                 AgentRole.PM: "Portfolio manager"}  # fmt: skip


def test_a_role_answers_under_its_own_key_only() -> None:
    risk: dict[str, object] = {"concerns": [], "max_size": 0.05, "reasons": "Small."}
    own = RiskTurn.model_validate(room_answer(AgentRole.RISK, risk)).own()
    assert isinstance(own, RiskAnswer) and own.max_size == 0.05
    with pytest.raises(ValidationError, match="answer under `risk`"):
        RiskTurn.model_validate({"analyst": None, "risk": None, "pm": None, "no_action": None})
    with pytest.raises(ValidationError, match="answer under `pm`"):
        PmTurn.model_validate(room_answer(AgentRole.RISK, risk))
    reject: dict[str, object] = {"outcome": "reject", "size": 0.0, "exit_triggers": [],
                                 "reasons": "No."}  # fmt: skip
    both = {**room_answer(AgentRole.RISK, risk), "pm": reject}
    with pytest.raises(ValidationError, match="leave every key but `risk` null"):
        RiskTurn.model_validate(both)


def test_only_the_analyst_answers_no_action_and_only_instead_of_a_proposal() -> None:
    own = AnalystTurn.model_validate(room_no_action(no_action())).own()
    assert isinstance(own, NoActionAnswer)
    proposal = AnalystTurn.model_validate(room_answer(AgentRole.ANALYST, analyst())).own()
    assert isinstance(proposal, AnalystAnswer)
    with pytest.raises(ValidationError, match="not both"):
        AnalystTurn.model_validate({**room_answer(AgentRole.ANALYST, analyst()),
                                    "no_action": no_action()})  # fmt: skip
    with pytest.raises(ValidationError, match="or under"):
        AnalystTurn.model_validate({"analyst": None, "risk": None, "pm": None, "no_action": None})
    risk: dict[str, object] = {"concerns": [], "max_size": 0.05, "reasons": "Small."}
    with pytest.raises(ValidationError, match="only the analyst answers `no_action`"):
        RiskTurn.model_validate({**room_answer(AgentRole.RISK, risk), "no_action": no_action()})
    with pytest.raises(ValidationError, match="answer under `pm`"):
        PmTurn.model_validate(room_no_action(no_action()))


def test_the_debate_rules_still_apply_inside_the_room_format() -> None:
    with turn_rules(RULES), pytest.raises(ValidationError, match="ticker must be SYNA"):
        AnalystTurn.model_validate(room_answer(AgentRole.ANALYST, analyst(ticker="OTHER")))


def test_request_role_reads_the_inputs() -> None:
    request = build_request(
        model="m", prompt=load_role_prompt(AgentRole.PM), inputs={"role": "pm", "x": 1},
        context={"c": "d"}, schema=PmTurn, max_tokens=10,
    )  # fmt: skip
    assert request_role(request) is AgentRole.PM
    no_role = build_request(
        model="m", prompt=load_role_prompt(AgentRole.PM), inputs={"x": 1}, context=None,
        schema=PmTurn, max_tokens=10,
    )  # fmt: skip
    assert request_role(no_role) is None


@pytest.mark.parametrize(
    ("grammar", "words"),
    [
        ("stop_loss:-0.2", "a stop-loss at −20.0% since the fill"),
        ("take_profit:0.35", "take profit at 35.0% since the fill"),
        # "Trails by" already says which way, so the gap is unsigned (no double negative).
        ("lag_spy:-0.15", "review if the return since the fill trails SPY's by 15.0%"),
        ("lag_spy:0.05", "lag_spy:0.05"),
        ("stop_loss:nan", "stop_loss:nan"),
        ("unknown:0.1", "unknown:0.1"),
        ("garbled", "garbled"),
    ],
)
def test_exit_triggers_reach_the_model_in_words(grammar: str, words: str) -> None:
    assert trigger_words(grammar) == words


def test_the_debate_config_is_set() -> None:
    debate = load_agents().debate
    assert debate.max_turns == 4  # analyst, risk, one revision, PM
    assert debate.max_proposals_per_day is not None
