"""Roles and answer schemas (WT-33 step 1): static rules, debate rules, prompts."""

import pytest
from pydantic import ValidationError

from glint.agents.roles import (
    PURPOSES,
    SCHEMAS,
    AnalystAnswer,
    ExitTrigger,
    PmAnswer,
    RiskAnswer,
    TurnRules,
    load_role_prompt,
    turn_rules,
)
from glint.contracts.config import load_agents, load_llm
from glint.contracts.enums import AgentRole, TradeAction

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
    }
    return {**base, **changes}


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
        assert prompt.name == PURPOSES[role]
        assert prompt.version.startswith("1+rules.")
        assert "paper" in prompt.system
        assert role in SCHEMAS
        assert max_tokens[PURPOSES[role]] > 0


def test_the_debate_config_is_set() -> None:
    debate = load_agents().debate
    assert debate.max_turns == 4  # analyst, risk, one revision, PM
    assert debate.max_proposals_per_day is not None
