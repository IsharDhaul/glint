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
    LimitStage,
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


class AgentTurn(_Model):
    order: int
    agent: AgentRole
    model: str
    prompt_version: str
    output: dict[str, Any] | None = Field(description="Null when withheld")
    grounded: bool
    withheld: bool
    created_at: datetime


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
