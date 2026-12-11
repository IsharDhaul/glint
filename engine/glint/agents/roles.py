"""The three roles and their answer schemas (WT-33 step 1; decision fields and no action, WT-64).

| Role | Answers with |
|---|---|
| analyst | a proposal, in a fixed order: what's new, thesis, variant view, valuation, the |
| | strongest case against; then action, size, cited claims, `p_thesis`, upside and downside, |
| | exit triggers, kill criteria, key unknowns, review horizon, conviction |
| analyst | or **no action**, with a reason code, when the case doesn't support a trade |
| risk | concerns, the largest size it accepts, reasons |
| pm | approve, resize or reject; size; exit triggers; reasons |

Sizes are target weights (the name's value after the trade as a fraction of NAV), the same unit
the limit checker uses. A size an agent gives is its *choice*: the limit checker, not the model,
sets the size that can trade (principle 11).

**Choices, not facts (principle 10).** `p_thesis`, `upside`, `downside`, the size, conviction and
every threshold are number fields: the analyst's own choices, labelled as choices wherever they
are shown. `p_thesis` is an estimate, never a fact. Code compares it with
`abstain.min_p_thesis` (config/agents.yaml) on the analyst's first proposal only: below it the
debate turns that proposal into no action, whatever the prose says (NEBULA.md N3;
`debate.abstention`). A revision after the risk manager's challenge isn't compared (decided
2026-12-11); it goes on to the PM with its `p_thesis` shown. In a holding review only an add is
compared. The schema doesn't know the threshold, so the model's own answer is stored as it was
given.

**Checked as part of grounding.** Some rules depend on the debate (the ticker, the digest's
claim keys, the configured review horizons, the name's current weight). The debate sets them in
`turn_rules` around each gateway call, and the schemas' validators read them, so an answer that
breaks one fails schema validation inside the gateway: it is sent back once with the reason,
then withheld, exactly like an invented number. Inside a debate a proposal must also carry every
decision field. Outside a debate (`turn_rules` unset) only the static rules apply, and the
decision fields may be missing: a proposal stored before WT-64 still reads.

**Exit triggers** are structured (`kind`, `threshold`) and stored in WT-26's grammar
(`stop_loss:-0.15`), which the outcome reviews evaluate. A threshold is a number field, so it is
the model's own choice in grounding's terms; its sign must make sense for its kind.

**Kill criteria** say how the analyst would know the thesis is wrong. Each is either one of the
proposal's exit triggers, named by kind (code evaluates it), or a condition a filing would show,
in words (the next review reads it).
"""

import json
from collections.abc import Generator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any, ClassVar, Literal, cast

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    PrivateAttr,
    field_validator,
    model_validator,
)

from glint.contracts.enums import AgentRole, DecisionOutcome, NoActionReason, TradeAction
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

NO_ACTION_REASONS: dict[NoActionReason, str] = {
    NoActionReason.MISSING_DATA: "a figure the thesis would rest on is missing or not meaningful",
    NoActionReason.STALE_DATA: "the latest filing or price is too old to act on",
    NoActionReason.CONFLICTING_FILINGS: "the filings' figures disagree with each other",
    NoActionReason.LOW_PROBABILITY: "you can state a thesis but don't think it likely enough",
    NoActionReason.NO_NEW_EVIDENCE: "nothing is new since the earlier decision on this company",
}
"""What each reason code means, as the analyst reads it: in the answer format and in its inputs
(`allowed.no_action_reasons`). The codes are upper case, and grounding reads an upper-case word
in an answer as a ticker unless the inputs hold it, so the inputs must carry them
(tests/agents/test_no_action.py runs every code through the gateway)."""

DECISION_FIELDS = (
    "whats_new",
    "valuation",
    "case_against",
    "p_thesis",
    "upside",
    "downside",
    "kill_criteria",
    "key_unknowns",
)
"""What WT-64 added to a proposal. Required inside a debate; null on proposals stored before."""


@dataclass(frozen=True)
class TurnRules:
    """What one debate's answers are checked against, beyond the schema itself."""

    ticker: str
    claim_keys: frozenset[str]
    review_horizons: tuple[int, ...]
    current_weight: float
    # A holding review (WT-66): the evidence ids its answer may cite, and the kill criteria it
    # must check, each by the id the inputs give it.
    review: bool = False
    evidence_ids: frozenset[str] = frozenset()
    criteria: tuple[str, ...] = ()
    # A review's revision: +1 when the first proposal raised the weight, -1 when it lowered it.
    # The risk manager assessed that trade, so the revision stays on its side (0: no revision).
    side: int = 0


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


class KillCriterion(_Answer):
    """One way the analyst would know the thesis is wrong: an exit trigger or a filing condition."""

    exit_trigger: TriggerKind | None = Field(
        description="One of your exit triggers, named by its kind: code evaluates it. Null when "
        "this criterion is a filing condition."
    )
    filing_condition: str | None = Field(
        description="What a filing would show if the thesis is wrong, in one sentence: the next "
        "review reads it. Name the figure and the direction, using only figures the digest "
        "shows. Null when this criterion is an exit trigger."
    )

    @model_validator(mode="after")
    def _one_or_the_other(self) -> "KillCriterion":
        words = (self.filing_condition or "").strip()
        if self.filing_condition is not None and not words:
            raise ValueError("a filing condition needs words")
        if (self.exit_trigger is None) == (self.filing_condition is None):
            raise ValueError(
                "a kill criterion is an exit trigger or a filing condition: fill exactly one"
            )
        return self


class KeyUnknown(_Answer):
    """Something the analyst doesn't know that would change the call."""

    question: str = Field(min_length=1, description="What you don't know, in one sentence")
    resolved_by: str = Field(
        min_length=1, description="The signal that would resolve it: a filing, a figure, a date"
    )


def _check_unknowns(unknowns: list[KeyUnknown] | None) -> list[KeyUnknown] | None:
    for u in unknowns or []:
        if not u.question.strip() or not u.resolved_by.strip():
            raise ValueError("a key unknown needs a question and the signal that resolves it")
    return unknowns


class AnalystAnswer(_Answer):
    """The analyst's proposal (or its one revision). The prose comes first, in a fixed order,
    and the answer after it, so the model writes its reasons before its numbers."""

    ticker: str = Field(description="The ticker under debate, as given")
    whats_new: str | None = Field(
        default=None,
        description="What changed most recently, from the digest and the inputs: the latest "
        "period against the one before, or since the earlier decision on this company if there "
        "is one. Say so if nothing is new.",
    )
    thesis: str = Field(description="Why, in a short paragraph, from the inputs")
    variant_view: str = Field(description="Where you differ from the obvious reading, and why")
    valuation: str | None = Field(
        default=None,
        description="What the price asks you to believe, from the digest's own valuation "
        "figures (multiples, comparable companies, the discounted cash flow and what the price "
        "implies). No figure of your own.",
    )
    case_against: str | None = Field(
        default=None,
        description="The strongest case against this trade, as someone who disagrees would put "
        "it, from the inputs",
    )
    action: TradeAction = Field(
        description="buy (a new name), add (to a holding), trim (part of a holding) or sell (all)"
    )
    size: float = Field(
        ge=0,
        le=1,
        description="Target weight after the trade, a fraction of NAV (0.05 = 5%). Your choice; "
        "the limit checker sets the size that can trade.",
    )
    cited_claims: list[str] = Field(
        min_length=1, description="Keys from the `claims` list that the thesis rests on"
    )
    p_thesis: float | None = Field(
        default=None,
        ge=0,
        le=1,
        description="0 to 1: the probability that the thesis plays out by the review horizon. "
        "Your estimate, never a fact. Give the number you believe: code turns a proposal with a "
        "low one into no action.",
    )
    upside: float | None = Field(
        default=None,
        description="The price return over the review horizon in your good case, a fraction "
        "above zero (0.25 = +25%). Your choice.",
    )
    downside: float | None = Field(
        default=None,
        description="The price return over the review horizon in your bad case, a fraction "
        "between -1 and 0 (-0.2 = -20%). Your choice.",
    )
    exit_triggers: list[ExitTrigger] = Field(min_length=1, max_length=3)
    kill_criteria: list[KillCriterion] | None = Field(
        default=None,
        min_length=1,
        max_length=3,
        description="One to three ways you would know the thesis is wrong",
    )
    key_unknowns: list[KeyUnknown] | None = Field(
        default=None,
        max_length=3,
        description="Up to three things you don't know that would change the call; empty if none",
    )
    review_horizon_days: int = Field(description="One of the allowed review horizons")
    conviction: float = Field(ge=0, le=1, description="0 to 1: your conviction. Your choice.")

    _triggers = field_validator("exit_triggers")(_check_triggers)
    _unknowns = field_validator("key_unknowns")(_check_unknowns)

    @model_validator(mode="after")
    def _ranges_fit(self) -> "AnalystAnswer":
        if self.upside is not None and not self.upside > 0:
            raise ValueError("upside must be above zero")
        if self.downside is not None and not -1 < self.downside < 0:
            raise ValueError("downside must be between -1 and 0")
        kinds = {t.kind for t in self.exit_triggers}
        named = [k.exit_trigger for k in self.kill_criteria or [] if k.exit_trigger is not None]
        if len(set(named)) != len(named):
            raise ValueError("name each exit trigger in at most one kill criterion")
        unknown = [k for k in named if k not in kinds]
        if unknown:
            raise ValueError(
                f"kill criteria name exit triggers you didn't give: {unknown}; a kill criterion's"
                " exit_trigger must be the kind of one of your exit_triggers"
            )
        return self

    @model_validator(mode="after")
    def _fits_the_debate(self) -> "AnalystAnswer":
        rules = active_rules()
        if rules is None:
            return self
        missing = [name for name in DECISION_FIELDS if getattr(self, name) is None]
        if missing:
            raise ValueError(f"a proposal needs every decision field; null: {missing}")
        _check_ticker(self.ticker, rules)
        _check_claims(self.cited_claims, rules)
        if self.review_horizon_days not in rules.review_horizons:
            allowed = ", ".join(str(h) for h in rules.review_horizons)
            raise ValueError(f"review_horizon_days must be one of {allowed}")
        _check_action(self.action, self.size, rules.current_weight)
        return self


def _check_ticker(ticker: str, rules: TurnRules) -> None:
    if ticker.strip().upper() != rules.ticker.upper():
        raise ValueError(f"ticker must be {rules.ticker}, the name under debate")


def _check_claims(cited: list[str], rules: TurnRules) -> None:
    unknown = [k for k in cited if k not in rules.claim_keys]
    if unknown:
        raise ValueError(f"cited_claims names keys that aren't in `claims`: {unknown}")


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


class NoActionAnswer(_Answer):
    """The analyst's answer when the case doesn't support a trade: a normal answer (WT-64)."""

    ticker: str = Field(description="The ticker under debate, as given")
    whats_new: str = Field(
        description="What changed most recently, from the digest and the inputs. Say so if "
        "nothing is new."
    )
    explanation: str = Field(
        min_length=1, description="Why no action, in a short paragraph, from the inputs"
    )
    reason: NoActionReason = Field(
        description="One of the allowed reasons: "
        + "; ".join(f"{code.value}: {meaning}" for code, meaning in NO_ACTION_REASONS.items())
    )
    cited_claims: list[str] = Field(
        description="Keys from the `claims` list your explanation rests on; empty if none"
    )
    p_thesis: float | None = Field(
        ge=0,
        le=1,
        description="0 to 1: the probability you give the best thesis you can state. Your "
        "estimate, never a fact. Required for LOW_PROBABILITY; null when you can't form one.",
    )
    key_unknowns: list[KeyUnknown] = Field(
        max_length=3,
        description="Up to three things you don't know that would change the call; empty if none",
    )

    _unknowns = field_validator("key_unknowns")(_check_unknowns)

    @model_validator(mode="after")
    def _fits(self) -> "NoActionAnswer":
        if self.reason is NoActionReason.LOW_PROBABILITY and self.p_thesis is None:
            raise ValueError("LOW_PROBABILITY needs your p_thesis")
        rules = active_rules()
        if rules is not None:
            _check_ticker(self.ticker, rules)
            _check_claims(self.cited_claims, rules)
        return self


# --- A holding review's answer (WT-66) ------------------------------------------------------------

REVIEW_PURPOSE = "agent_review"
"""The analyst's review turn: its own `max_tokens` in config/llm.yaml and its own `llm_calls`
rows, so `glint llm usage` lists what reviews cost apart from proposals."""


class HoldCode(StrEnum):
    """Why a review holds. The analyst picks one; code sets NO_NEW_EVIDENCE when a trade cites
    nothing new (NEBULA.md N4)."""

    THESIS_INTACT = "THESIS_INTACT"
    NO_NEW_EVIDENCE = "NO_NEW_EVIDENCE"
    MISSING_DATA = "MISSING_DATA"
    STALE_DATA = "STALE_DATA"
    CONFLICTING_FILINGS = "CONFLICTING_FILINGS"


HOLD_REASONS: dict[HoldCode, str] = {
    HoldCode.THESIS_INTACT: "something is new, you read it, and the thesis still stands",
    HoldCode.NO_NEW_EVIDENCE: "nothing is new since the last look",
    HoldCode.MISSING_DATA: "a figure the thesis rests on is missing or not meaningful",
    HoldCode.STALE_DATA: "the latest filing or price is too old to act on",
    HoldCode.CONFLICTING_FILINGS: "the filings' figures disagree with each other",
}
"""What each hold reason means, as the analyst reads it in its inputs (`allowed.hold_reasons`).
As with `NO_ACTION_REASONS`, the inputs must carry the codes: grounding reads an upper-case word
in an answer as a ticker unless the inputs hold it."""

REVIEW_ACTIONS = {
    TradeAction.ADD.value: "raise the holding's weight",
    TradeAction.TRIM.value: "lower it, to a weight above zero",
    TradeAction.SELL.value: "sell all of it: a size of zero",
}
"""The trades a review may propose. A hold is answered under `hold`, not as an action."""


class CriterionCheck(_Answer):
    """One of the last decision's kill criteria, checked against what is new."""

    criterion: str = Field(description="The kill criterion's id, as the inputs give it")
    status: Literal["met", "not_met", "cannot_tell"] = Field(
        description="met: a quote or a figure in what is new shows it; not_met: what is new "
        "shows the opposite or leaves it as it was; cannot_tell: nothing new bears on it"
    )
    shown_by: list[str] = Field(
        description="What shows it: ids of new evidence items, keys of claims. Empty unless met."
    )

    @model_validator(mode="after")
    def _met_names_what_shows_it(self) -> "CriterionCheck":
        if self.status == "met" and not self.shown_by:
            raise ValueError(
                f"criterion {self.criterion} is met only if something shows it: name the"
                " evidence ids or the claim keys in shown_by"
            )
        return self


def _check_review(
    cited_evidence: list[str], criteria: list[CriterionCheck], rules: TurnRules
) -> None:
    """A review answer against its debate: it cites only evidence it was shown, and checks
    every kill criterion it was asked to, once."""
    unknown = [i for i in cited_evidence if i not in rules.evidence_ids]
    if unknown:
        raise ValueError(f"cited_evidence names ids that aren't in the new evidence: {unknown}")
    ids = [c.criterion for c in criteria]
    if len(set(ids)) != len(ids):
        raise ValueError("check each kill criterion once")
    extra = [i for i in ids if i not in rules.criteria]
    missing = [i for i in rules.criteria if i not in ids]
    if extra or missing:
        raise ValueError(
            "criteria must list exactly the kill criteria marked as checked by you"
            f" ({list(rules.criteria)}); missing: {missing}; not among them: {extra}"
        )
    for c in criteria:
        bad = [i for i in c.shown_by if i not in rules.evidence_ids | rules.claim_keys]
        if bad:
            raise ValueError(
                f"criterion {c.criterion}: shown_by names what is neither a new evidence id"
                f" nor a claim key: {bad}"
            )


class _ReviewHead(_Answer):
    """What a stored review answer opens with: the kill criteria, checked before anything else
    was written."""

    criteria: list[CriterionCheck] = Field(
        description="One entry for each kill criterion the inputs mark as checked by you; "
        "empty if there are none"
    )


class ReviewHold(_ReviewHead):
    """The review's hold, as a turn stores it: the position stays as it is."""

    ticker: str
    whats_new: str
    explanation: str = Field(min_length=1)
    reason: HoldCode
    cited_claims: list[str]
    cited_evidence: list[str]
    p_thesis: float | None = Field(ge=0, le=1)
    key_unknowns: list[KeyUnknown] = Field(max_length=3)

    _unknowns = field_validator("key_unknowns")(_check_unknowns)

    @model_validator(mode="after")
    def _fits(self) -> "ReviewHold":
        if self.p_thesis is None and self.reason in (
            HoldCode.THESIS_INTACT,
            HoldCode.NO_NEW_EVIDENCE,
        ):
            raise ValueError(f"{self.reason.value} needs your p_thesis")
        rules = active_rules()
        if rules is not None:
            _check_ticker(self.ticker, rules)
            _check_claims(self.cited_claims, rules)
            _check_review(self.cited_evidence, self.criteria, rules)
        return self


class ReviewTrade(AnalystAnswer, _ReviewHead):
    """The review's trade, as a turn stores it: an add, a trim or a sell. A proposal in every
    other way, so the limit checker, the risk manager and the PM read it as they read any
    proposal."""

    cited_evidence: list[str]

    @model_validator(mode="after")
    def _fits_the_review(self) -> "ReviewTrade":
        if self.action is TradeAction.BUY:
            raise ValueError("a review trades a holding: add, trim or sell")
        rules = active_rules()
        if rules is not None:
            _check_review(self.cited_evidence, self.criteria, rules)
            if rules.side and (self.size - rules.current_weight) * rules.side <= 0:
                was = "an add" if rules.side > 0 else "a trim or a sell"
                raise ValueError(
                    f"your first proposal was {was}, and the risk manager answered that: revise"
                    " it to a smaller trade the same way, or hold"
                )
        return self


class HoldPart(_Answer):
    """What only a hold says."""

    explanation: str = Field(
        min_length=1, description="Why the position stays as it is, in a short paragraph"
    )
    reason: HoldCode = Field(
        description="One of the allowed reasons: "
        + "; ".join(f"{code.value}: {meaning}" for code, meaning in HOLD_REASONS.items())
    )


class TradePart(_Answer):
    """What only a trade says: the reasons in a fixed order, then the choices."""

    thesis: str = Field(description="Why this trade, from what is new")
    variant_view: str = Field(description="Where you differ from the obvious reading, and why")
    valuation: str = Field(
        description="What the price asks you to believe, from the digest's own valuation "
        "figures. No figure of your own."
    )
    case_against: str = Field(
        description="The strongest case against this trade, as someone who disagrees would "
        "put it. For a trim or a sell, that is the case for holding."
    )
    action: Literal["add", "trim", "sell"] = Field(
        description="add (raise the holding's weight), trim (lower it, above zero) or sell (all)"
    )
    size: float = Field(
        ge=0,
        le=1,
        description="Target weight after the trade, a fraction of NAV (0.05 = 5%); zero for a "
        "sell. Your choice; the limit checker sets the size that can trade.",
    )
    upside: float = Field(
        description="The shares' price return over the review horizon, from here, in your good "
        "case: a fraction above zero. Your choice."
    )
    downside: float = Field(
        description="The same in your bad case: a fraction between -1 and 0. Your choice."
    )
    exit_triggers: list[ExitTrigger] = Field(min_length=1, max_length=3)
    kill_criteria: list[KillCriterion] = Field(
        min_length=1,
        max_length=3,
        description="One to three ways you would know the thesis as it now stands is wrong",
    )
    review_horizon_days: int = Field(description="One of the allowed review horizons")
    conviction: float = Field(ge=0, le=1, description="0 to 1: your conviction. Your choice.")


_SHARED = (
    "criteria",
    "ticker",
    "whats_new",
    "cited_claims",
    "cited_evidence",
    "p_thesis",
    "key_unknowns",
)
"""The fields every review answer gives, a hold and a trade alike."""


class ReviewAnswer(_Answer):
    """A holding review's answer as the model writes it: what every answer gives, and either
    `hold` or `trade`.

    The shared fields sit at the top level and the two parts hold only what differs, because the
    API compiles an answer format into a grammar and refuses one that is too large: two whole
    alternative objects, each with its own kill-criteria list and nullable fields, were refused
    ("The compiled grammar is too large"). `own` gives the answer as a turn stores it, a
    `ReviewHold` or a `ReviewTrade`, checked against its debate's rules."""

    criteria: list[CriterionCheck] = Field(
        description="First: one entry for each kill criterion the inputs mark as checked by "
        "you; empty if there are none"
    )
    ticker: str = Field(description="The holding under review, as given")
    whats_new: str = Field(
        description="What changed since the last look, from the new evidence and the digest. "
        "Say so if nothing did."
    )
    hold: HoldPart | None = Field(
        description="The position stays as it is. Null when you propose a trade."
    )
    trade: TradePart | None = Field(description="An add, a trim or a sell. Null when you hold.")
    cited_claims: list[str] = Field(
        description="Keys from the `claims` list your answer rests on. A trade needs at least "
        "one; a hold may give none."
    )
    cited_evidence: list[str] = Field(
        description="Ids of the new evidence items your answer rests on; empty if none. A trade "
        "that cites no evidence item and no new claim becomes a hold."
    )
    p_thesis: float | None = Field(
        ge=0,
        le=1,
        description="0 to 1: the probability, as you see it now, that the thesis for owning "
        "this company plays out by the review horizon. Your estimate, never a fact. Null only "
        "on a hold for which you can't form one.",
    )
    key_unknowns: list[KeyUnknown] = Field(
        max_length=3,
        description="Up to three things you don't know that would change the call; empty if none",
    )
    _own: ReviewHold | ReviewTrade | None = PrivateAttr(default=None)

    @model_validator(mode="after")
    def _one_or_the_other(self) -> "ReviewAnswer":
        if (self.hold is None) == (self.trade is None):
            raise ValueError("answer under `hold` or under `trade`: fill exactly one")
        shared = {name: getattr(self, name) for name in _SHARED}
        if self.hold is not None:
            self._own = ReviewHold(**shared, **dict(self.hold))
        else:
            assert self.trade is not None
            self._own = ReviewTrade(**shared, **dict(self.trade))
        return self

    def own(self) -> _Answer:
        """The answer as a turn stores it: the hold, or the trade."""
        assert self._own is not None
        return self._own


def review_answer(kind: Literal["hold", "trade"], answer: Mapping[str, Any]) -> dict[str, Any]:
    """A stored hold or trade (`ReviewHold`, `ReviewTrade`, as a mapping) in the format the
    model writes: the shared fields at the top, the rest under `kind`. For tests and evals."""
    out: dict[str, Any] = {name: answer.get(name) for name in _SHARED}
    out["hold"], out["trade"] = None, None
    out[kind] = {k: v for k, v in answer.items() if k not in _SHARED}
    return out


def is_review(output: Mapping[str, Any]) -> bool:
    """Whether a stored analyst output is a review's answer (only those check kill criteria)."""
    return "criteria" in output and "cited_evidence" in output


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
"""Each role's own answer: what a turn stores and the debate reads. An analyst's turn may store
a `NoActionAnswer` instead: read a stored turn with `stored_answer`."""

NO_ACTION_KEY = "no_action"
"""The room answer's fourth key: the analyst's no action."""


def is_no_action(output: Mapping[str, Any]) -> bool:
    """Whether a stored analyst output is a `NoActionAnswer` (it has a reason and no action)."""
    return "reason" in output and "action" not in output


def stored_answer(role: AgentRole, output: Mapping[str, Any]) -> _Answer:
    """A stored turn's output as its answer: the role's own, or the analyst's no action.

    Only the static rules apply, whatever debate is running: a stored answer passed its own
    debate's rules when it was given, and one stored before WT-64 has no decision fields."""
    token = _RULES.set(None)
    try:
        if role is AgentRole.ANALYST and is_review(output):
            shape = ReviewHold if is_no_action(output) else ReviewTrade
            return shape.model_validate(output)
        if role is AgentRole.ANALYST and is_no_action(output):
            return NoActionAnswer.model_validate(output)
        return ANSWERS[role].model_validate(output)
    finally:
        _RULES.reset(token)


class RoomAnswer(_Answer):
    """One answer format for every role (WT-54), so all three roles' requests send the same
    `output_config.format` and share one cached prefix: changing the format invalidates the
    prompt cache, and so would a system prompt per role. The role named in the inputs fills its
    key and leaves the others null; the analyst may fill `no_action` instead of `analyst`
    (WT-64). `_RoleAnswer` checks that, so a wrong-shaped answer fails validation inside the
    gateway (sent back once with the reason, then withheld)."""

    analyst: AnalystAnswer | None = Field(
        description="Your proposal when the inputs' role is analyst; null otherwise"
    )
    risk: RiskAnswer | None = Field(
        description="Your answer when the inputs' role is risk; null otherwise"
    )
    pm: PmAnswer | None = Field(description="Your call when the inputs' role is pm; null otherwise")
    no_action: NoActionAnswer | None = Field(
        description="Only when the inputs' role is analyst and the case doesn't support a "
        "trade: your no action, with `analyst` null. Null otherwise."
    )


class _RoleAnswer(RoomAnswer):
    # No docstring: pydantic would put it in the JSON schema, and every role's schema must be
    # byte-identical (tests/agents/test_roles.py checks it).
    model_config = ConfigDict(extra="forbid", title="RoomAnswer")
    role: ClassVar[AgentRole]

    @model_validator(mode="after")
    def _only_this_role(self) -> "_RoleAnswer":
        mine = self.role.value
        if self.role is AgentRole.ANALYST:
            if self.analyst is None and self.no_action is None:
                raise ValueError(
                    "the inputs' role is analyst: answer under `analyst` (a proposal) or under"
                    " `no_action`"
                )
            if self.analyst is not None and self.no_action is not None:
                raise ValueError("answer under `analyst` or under `no_action`, not both")
        else:
            if getattr(self, mine) is None:
                raise ValueError(f"the inputs' role is {mine}: answer under `{mine}`")
            if self.no_action is not None:
                raise ValueError(f"only the analyst answers `no_action`; leave it null for {mine}")
        filled = [r.value for r in AgentRole if r.value != mine and getattr(self, r.value)]
        if filled:
            raise ValueError(f"leave every key but `{mine}` null; {filled} filled")
        return self

    def own(self) -> _Answer:
        """This role's answer (for the analyst: its proposal, or its no action)."""
        if self.role is AgentRole.ANALYST and self.no_action is not None:
            return self.no_action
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
REVIEW_PROMPT = PROMPTS_DIR / "review.md"

_INPUTS_OPEN, _INPUTS_CLOSE = "<inputs>\n", "\n</inputs>"


def room_answer(role: AgentRole, answer: Mapping[str, Any]) -> dict[str, Any]:
    """`answer` in the room's one format: under `role`'s key, every other key null."""
    out: dict[str, Any] = {r.value: (dict(answer) if r is role else None) for r in AgentRole}
    out[NO_ACTION_KEY] = None
    return out


def room_no_action(answer: Mapping[str, Any]) -> dict[str, Any]:
    """The analyst's no action in the room's one format: under `no_action`, the roles null."""
    out: dict[str, Any] = {r.value: None for r in AgentRole}
    out[NO_ACTION_KEY] = dict(answer)
    return out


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


def load_review_prompt() -> Prompt:
    """The analyst's holding-review prompt (WT-66), with Glint's grounding rules appended. A
    review that holds is one turn, so it shares no cached prefix with the room's roles and has
    its own prompt and answer format: the room's stay byte for byte what they were, and so do
    their recordings."""
    return load_prompt(REVIEW_PROMPT)
