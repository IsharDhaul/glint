"""Agent-room bodies (PLAN.md §4.7; built in WT-33, mode in WT-35)."""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from glint.contracts.api import ApiResponse
from glint.contracts.enums import (
    AgentRole,
    DebateStatus,
    DecisionOutcome,
    Direction,
    FundMode,
    KillCriterionKind,
    LimitStage,
    NoActionReason,
    TradeAction,
)
from glint.contracts.fund import LimitResult


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ProposalRequest(_Model):
    """Start a debate on a name by hand (the runner proposes from saved screens)."""

    ticker: str
    action: TradeAction = TradeAction.BUY
    direction: Direction = Direction.LONG
    report_id: str | None = None


class Proposal(_Model):
    id: str
    fund_id: str
    ticker: str
    cik: str
    action: TradeAction
    direction: Direction
    size: float
    report_id: str | None
    pitch_id: str | None
    created_at: datetime


class KillCriterion(_Model):
    """One way the analyst would know the thesis is wrong (WT-64)."""

    kind: KillCriterionKind
    trigger: str | None = Field(
        default=None,
        description="exit_trigger: one of the analyst's exit triggers, in WT-26's grammar "
        "(`stop_loss:-0.15`). The outcome reviews evaluate the decision's exit triggers, so "
        "code evaluates this one only if the decision keeps it (the PM may set its own). Null "
        "for a filing condition.",
    )
    condition: str | None = Field(
        default=None,
        description="filing_condition: what a filing would show, in the analyst's words; the "
        "next review reads it. Null for an exit trigger.",
    )


class KeyUnknown(_Model):
    """Something the analyst doesn't know that would change the call (WT-64)."""

    question: str
    resolved_by: str = Field(description="The signal that would resolve it")


class NoAction(_Model):
    """Why a turn ended its debate with no action (WT-64, NEBULA.md N3)."""

    reason: NoActionReason
    forced: bool = Field(
        description="True when code turned the answer into no action (`p_thesis` below "
        "`abstain.min_p_thesis`); the model's own answer stays in `output`. False when the "
        "analyst answered no action itself."
    )
    explanation: str | None = Field(
        default=None, description="The analyst's words, or the rule code applied"
    )
    min_p_thesis: float | None = Field(
        default=None, ge=0, le=1, description="The threshold in force, when forced"
    )


class AgentTurn(_Model):
    """One turn. The decision fields (WT-64) are the analyst's choices, read from its answer:
    null on risk and PM turns, on withheld turns and on rows stored before WT-64."""

    order: int
    agent: AgentRole
    model: str
    prompt_version: str
    output: dict[str, Any] | None = Field(description="Null when withheld")
    grounded: bool
    withheld: bool
    created_at: datetime
    p_thesis: float | None = Field(
        default=None,
        ge=0,
        le=1,
        description="The analyst's probability that the thesis plays out by the review "
        "horizon. The agent's estimate, never a fact.",
    )
    upside: float | None = Field(
        default=None,
        description="The analyst's good-case price return over the review horizon, a fraction. "
        "The agent's choice.",
    )
    downside: float | None = Field(
        default=None,
        description="The analyst's bad-case price return over the review horizon, a negative "
        "fraction. The agent's choice.",
    )
    kill_criteria: list[KillCriterion] | None = Field(
        default=None, description="1 to 3 on a proposal"
    )
    key_unknowns: list[KeyUnknown] | None = Field(default=None, description="At most 3")
    no_action: NoAction | None = Field(
        default=None, description="Set on the turn that ended the debate with no action"
    )


class LimitCheck(_Model):
    stage: LimitStage
    mandate_version: int
    results: list[LimitResult]
    passed: bool
    max_size: float


class Decision(_Model):
    mode: FundMode
    actor: str
    outcome: DecisionOutcome
    size: float | None
    reason: str | None
    exit_triggers: list[str]
    created_at: datetime


class DebateSummary(_Model):
    id: str = Field(description="The proposal id")
    ticker: str
    status: DebateStatus
    created_at: datetime


class Debate(DebateSummary):
    proposal: Proposal
    turns: list[AgentTurn]
    checks: list[LimitCheck]
    decision: Decision | None


class DebateListResponse(ApiResponse):
    debates: list[DebateSummary]


class DebateResponse(ApiResponse):
    debate: Debate


class RoomEvent(_Model):
    """One SSE event per finished turn, check or decision; a turn only after grounding (D21)."""

    kind: Literal["turn", "check", "decision", "status"]
    debate_id: str
    turn: AgentTurn | None = None
    check: LimitCheck | None = None
    decision: Decision | None = None
    status: DebateStatus | None = None


class DecisionRequest(_Model):
    outcome: Literal[DecisionOutcome.APPROVE, DecisionOutcome.REJECT]
    size: float | None = Field(default=None, gt=0, description="Up to the checked maximum")
    reason: str | None = None


class DecisionResponse(ApiResponse):
    debate: Debate


class ModeRequest(_Model):
    mode: FundMode


class ModeResponse(ApiResponse):
    mode: FundMode
    gate_met: bool = Field(description="Autonomous needs the gate in config/agents.yaml (D8)")
    gate_reason: str | None
