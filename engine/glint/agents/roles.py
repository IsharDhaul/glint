"""The three roles and their answer schemas (WT-33 step 1).

| Role | Answers with |
|---|---|
| analyst | action, ticker, size, thesis, variant view, cited claims, exit triggers, review |
| | horizon, conviction |
| risk | concerns, the largest size it accepts, reasons |
| pm | approve, resize or reject; size; exit triggers; reasons |

Sizes are target weights (the name's value after the trade as a fraction of NAV), the same unit
the limit checker uses. A size an agent gives is its *choice*: the limit checker, not the model,
sets the size that can trade (principle 11).

**Checked as part of grounding.** Some rules depend on the debate (the ticker, the digest's
claim keys, the configured review horizons, the name's current weight). The debate sets them in
`turn_rules` around each gateway call, and the schemas' validators read them, so an answer that
breaks one fails schema validation inside the gateway: it is sent back once with the reason,
then withheld, exactly like an invented number. Outside a debate (`turn_rules` unset) only the
static rules apply.

**Exit triggers** are structured (`kind`, `threshold`) and stored in WT-26's grammar
(`stop_loss:-0.15`), which the outcome reviews evaluate. A threshold is a number field, so it is
the model's own choice in grounding's terms; its sign must make sense for its kind.
"""

import json
from collections.abc import Generator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from pathlib import Path
from typing import Any, ClassVar, Literal, cast

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from glint.contracts.enums import AgentRole, DecisionOutcome, TradeAction
from glint.llm.prompts import Prompt, load_prompt

PROMPTS_DIR = Path(__file__).parent / "prompts"

PURPOSES: dict[AgentRole, str] = {
    AgentRole.ANALYST: "agent_analyst",
    AgentRole.RISK: "agent_risk",
    AgentRole.PM: "agent_pm",
}
"""Each role's gateway purpose: its `max_tokens` in config/llm.yaml and its `llm_calls` rows."""

TriggerKind = Literal["stop_loss", "take_profit", "lag_spy"]

SIZE_TOLERANCE = 1e-9
"""Weights within this of each other are the same weight (float noise, not a different trade)."""


@dataclass(frozen=True)
class TurnRules:
    """What one debate's answers are checked against, beyond the schema itself."""

    ticker: str
    claim_keys: frozenset[str]
    review_horizons: tuple[int, ...]
    current_weight: float


_RULES: ContextVar[TurnRules | None] = ContextVar("glint_agent_turn_rules", default=None)


@contextmanager
def turn_rules(rules: TurnRules) -> Generator[None]:
    """Check answers parsed inside this block against `rules`."""
    token = _RULES.set(rules)
    try:
        yield
    finally:
        _RULES.reset(token)


def active_rules() -> TurnRules | None:
    return _RULES.get()


class _Answer(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ExitTrigger(_Answer):
    """One exit condition the outcome reviews can evaluate (WT-26's grammar)."""

    kind: TriggerKind = Field(
        description="stop_loss: return since the fill falls to the threshold; take_profit: "
        "return since the fill reaches it; lag_spy: return since the fill minus SPY's falls to it"
    )
    threshold: float = Field(
        description="A fraction: -0.15 is -15%. Negative for stop_loss and lag_spy, positive for "
        "take_profit. Your choice."
    )

    @model_validator(mode="after")
    def _sign_fits_kind(self) -> "ExitTrigger":
        if self.kind == "take_profit" and not self.threshold > 0:
            raise ValueError("a take_profit threshold must be above zero")
        if self.kind in ("stop_loss", "lag_spy") and not -1 < self.threshold < 0:
            raise ValueError(f"a {self.kind} threshold must be between -1 and 0")
        return self

    def grammar(self) -> str:
        """As stored in `decisions.exit_triggers_json` and read by `glint.fund.reviews`."""
        return f"{self.kind}:{self.threshold!r}"


def _check_triggers(triggers: list[ExitTrigger]) -> list[ExitTrigger]:
    kinds = [t.kind for t in triggers]
    if len(set(kinds)) != len(kinds):
        raise ValueError("give each kind of exit trigger at most once")
    return triggers


class AnalystAnswer(_Answer):
    """The analyst's proposal (or its one revision)."""

    action: TradeAction = Field(
        description="buy (a new name), add (to a holding), trim (part of a holding) or sell (all)"
    )
    ticker: str = Field(description="The ticker under debate, as given")
    size: float = Field(
        ge=0,
        le=1,
        description="Target weight after the trade, a fraction of NAV (0.05 = 5%). Your choice; "
        "the limit checker sets the size that can trade.",
    )
    thesis: str = Field(description="Why, in a short paragraph, from the inputs")
    variant_view: str = Field(description="Where you differ from the obvious reading, and why")
    cited_claims: list[str] = Field(
        min_length=1, description="Keys from the `claims` list that the thesis rests on"
    )
    exit_triggers: list[ExitTrigger] = Field(min_length=1, max_length=3)
    review_horizon_days: int = Field(description="One of the allowed review horizons")
    conviction: float = Field(ge=0, le=1, description="0 to 1: your conviction. Your choice.")

    _triggers = field_validator("exit_triggers")(_check_triggers)

    @model_validator(mode="after")
    def _fits_the_debate(self) -> "AnalystAnswer":
        rules = active_rules()
        if rules is None:
            return self
        if self.ticker.strip().upper() != rules.ticker.upper():
            raise ValueError(f"ticker must be {rules.ticker}, the name under debate")
        unknown = [k for k in self.cited_claims if k not in rules.claim_keys]
        if unknown:
            raise ValueError(f"cited_claims names keys that aren't in `claims`: {unknown}")
        if self.review_horizon_days not in rules.review_horizons:
            allowed = ", ".join(str(h) for h in rules.review_horizons)
            raise ValueError(f"review_horizon_days must be one of {allowed}")
        _check_action(self.action, self.size, rules.current_weight)
        return self


def _check_action(action: TradeAction, size: float, current: float) -> None:
    """The action must say what the size does to the current weight."""
    held = current > SIZE_TOLERANCE
    if action is TradeAction.BUY and (held or size <= SIZE_TOLERANCE):
        raise ValueError("buy is for a name the fund doesn't hold, with a size above zero")
    if action is TradeAction.ADD and (not held or size <= current + SIZE_TOLERANCE):
        raise ValueError("add needs a holding and a size above its current weight")
    if action is TradeAction.TRIM and (
        not held or not SIZE_TOLERANCE < size < current - SIZE_TOLERANCE
    ):
        raise ValueError("trim needs a holding and a size between zero and its current weight")
    if action is TradeAction.SELL and (not held or size > SIZE_TOLERANCE):
        raise ValueError("sell needs a holding and a size of zero")


class RiskAnswer(_Answer):
    """The risk manager's read of the checked proposal."""

    concerns: list[str] = Field(description="Each concern in a sentence; empty if none")
    max_size: float = Field(
        ge=0,
        le=1,
        description="The largest target weight you accept, a fraction of NAV. Your choice.",
    )
    reasons: str = Field(description="Why that size, in a short paragraph")


class PmAnswer(_Answer):
    """The portfolio manager's call, put to the human (or, after WT-35's gate, final)."""

    outcome: DecisionOutcome = Field(
        description="approve the checked size, resize it, or reject the trade"
    )
    size: float = Field(
        ge=0,
        le=1,
        description="Target weight, a fraction of NAV. Your choice, at most the checked maximum.",
    )
    exit_triggers: list[ExitTrigger] = Field(max_length=3)
    reasons: str = Field(description="Why, in a short paragraph")

    _triggers = field_validator("exit_triggers")(_check_triggers)

    @model_validator(mode="after")
    def _a_trade_has_triggers(self) -> "PmAnswer":
        if self.outcome is not DecisionOutcome.REJECT and not self.exit_triggers:
            raise ValueError("approve and resize need at least one exit trigger")
        return self


ANSWERS: dict[AgentRole, type[_Answer]] = {
    AgentRole.ANALYST: AnalystAnswer,
    AgentRole.RISK: RiskAnswer,
    AgentRole.PM: PmAnswer,
}
"""Each role's own answer: what a turn stores and the debate reads."""


class RoomAnswer(_Answer):
    """One answer format for every role (WT-54), so all three roles' requests send the same
    `output_config.format` and share one cached prefix: changing the format invalidates the
    prompt cache, and so would a system prompt per role. The role named in the inputs fills its
    key and leaves the other two null; `_RoleAnswer` checks that, so a wrong-shaped answer fails
    validation inside the gateway (sent back once with the reason, then withheld)."""

    analyst: AnalystAnswer | None = Field(
        description="Your proposal when the inputs' role is analyst; null otherwise"
    )
    risk: RiskAnswer | None = Field(
        description="Your answer when the inputs' role is risk; null otherwise"
    )
    pm: PmAnswer | None = Field(description="Your call when the inputs' role is pm; null otherwise")


class _RoleAnswer(RoomAnswer):
    # No docstring: pydantic would put it in the JSON schema, and every role's schema must be
    # byte-identical (tests/agents/test_roles.py checks it).
    model_config = ConfigDict(extra="forbid", title="RoomAnswer")
    role: ClassVar[AgentRole]

    @model_validator(mode="after")
    def _only_this_role(self) -> "_RoleAnswer":
        mine = self.role.value
        if getattr(self, mine) is None:
            raise ValueError(f"the inputs' role is {mine}: answer under `{mine}`")
        filled = [r.value for r in AgentRole if r.value != mine and getattr(self, r.value)]
        if filled:
            raise ValueError(f"leave every key but `{mine}` null; {filled} filled")
        return self

    def own(self) -> _Answer:
        """This role's answer."""
        answer = getattr(self, self.role.value)
        assert isinstance(answer, ANSWERS[self.role])
        return answer


class AnalystTurn(_RoleAnswer):
    role = AgentRole.ANALYST


class RiskTurn(_RoleAnswer):
    role = AgentRole.RISK


class PmTurn(_RoleAnswer):
    role = AgentRole.PM


SCHEMAS: dict[AgentRole, type[_RoleAnswer]] = {
    AgentRole.ANALYST: AnalystTurn,
    AgentRole.RISK: RiskTurn,
    AgentRole.PM: PmTurn,
}
"""What each role's gateway call validates against. The wire schema is `RoomAnswer`'s for all
three."""

ROOM_PROMPT = PROMPTS_DIR / "room.md"

_INPUTS_OPEN, _INPUTS_CLOSE = "<inputs>\n", "\n</inputs>"


def room_answer(role: AgentRole, answer: Mapping[str, Any]) -> dict[str, Any]:
    """`answer` in the room's one format: under `role`'s key, the other two null."""
    return {r.value: (dict(answer) if r is role else None) for r in AgentRole}


def request_role(request: Mapping[str, Any]) -> AgentRole | None:
    """Which role a room request is for, from its inputs' `role` (the system prompt is the same
    for every role). For transports that play planted answers: the tests and the eval."""
    for block in request["messages"][0]["content"]:
        text = block.get("text", "")
        if text.startswith(_INPUTS_OPEN) and text.endswith(_INPUTS_CLOSE):
            inputs: object = json.loads(text[len(_INPUTS_OPEN) : -len(_INPUTS_CLOSE)])
            role = (
                cast("dict[str, object]", inputs).get("role") if isinstance(inputs, dict) else None
            )
            return next((r for r in AgentRole if r.value == role), None)
    return None


def load_role_prompt(role: AgentRole) -> Prompt:
    """The room's one prompt, the same for every role (the inputs' `role` picks the brief), with
    Glint's grounding rules appended (version `N+rules.M`). `role` is kept for callers."""
    del role
    return load_prompt(ROOM_PROMPT)
