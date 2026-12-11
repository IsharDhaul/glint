"""Agent-room bodies (PLAN.md §4.7; built in WT-33, mode in WT-35)."""

from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from glint.contracts.api import ApiResponse
from glint.contracts.enums import (
    AgentRole,
    DebateKind,
    DebateStatus,
    DecisionOutcome,
    Direction,
    FundMode,
    HoldReason,
    KillCriterionKind,
    LimitStage,
    NextReviewNoteCode,
    NextReviewStatus,
    NoActionReason,
    ProposalAction,
    ReviewTriggerKind,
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
    action: ProposalAction = Field(
        description="The trade asked for, or `hold` when the debate is a holding review (WT-66)"
    )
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
    """Why a turn ended its debate with no action (WT-64, NEBULA.md N3). In a holding review
    (WT-66) no action is a hold: the holding stays as it is."""

    reason: NoActionReason | HoldReason = Field(
        description="A no-action reason, or a reason only a review's hold has (THESIS_INTACT)"
    )
    forced: bool = Field(
        description="True when code turned the answer into no action: a first proposal's "
        "`p_thesis` below `abstain.min_p_thesis` or missing (a revision is not compared with "
        "the threshold; one with no `p_thesis` is still refused), a review's add below it, or a "
        "review's trade that cites nothing newer than the last review (NEBULA.md N4). The "
        "model's own answer stays in `output`. False when the analyst answered no action itself."
    )
    explanation: str | None = Field(
        default=None, description="The analyst's words, or the rule code applied"
    )
    min_p_thesis: float | None = Field(
        default=None,
        ge=0,
        le=1,
        description="The threshold this answer was compared with, when forced by it. Null for a "
        "revision: the threshold applies to the first proposal (rows stored before 2026-12-11 "
        "may carry it on a revision, when revisions were compared).",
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
        "horizon. The agent's estimate, never a fact. Code compares it with "
        "`abstain.min_p_thesis` on a first proposal and a review's add, never on a revision.",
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
    cited_evidence: list[str] | None = Field(
        default=None,
        description="Evidence item ids (WT-65) the analyst's answer cites in a holding review "
        "(WT-66); empty when it cites none. Null outside a review.",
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


class ReviewTrigger(_Model):
    """One reason a holding was due for review (WT-66). Code's, never a model's."""

    kind: ReviewTriggerKind
    detail: str = Field(description="The reason in words, with the figures code compared")


class NextReviewNote(_Model):
    """Why a holding has no next review date."""

    code: NextReviewNoteCode
    message: str


class NextReview(_Model):
    """When a holding is next reviewed, as `glint fund review --dry-run` would judge it at
    `NextReviewsResponse.session` (WT-66's triggers and cap). Code's, never a model's: a date
    is a config threshold applied to a stored date, and nothing is estimated."""

    ticker: str
    cik: str | None
    status: NextReviewStatus
    due_from: date | None = Field(
        description="due_now: the session. scheduled: the last look + `reviews.every_days`"
        " calendar days; the review runs at the first session on or after it, sooner if a"
        " trigger fires first. unavailable: null, and `note` says why"
    )
    triggers: list[ReviewTrigger] = Field(
        default_factory=list[ReviewTrigger], description="due_now: what fires, in code's words"
    )
    deferred: bool = Field(
        default=False,
        description="due_now, but past the session's cap (`reviews.max_per_session`): it waits"
        " for the next session, triggered names and larger positions first",
    )
    last_look: date | None = Field(
        default=None,
        description="The latest review of the holding, or the decision that last traded it",
    )
    reviewed: bool | None = Field(
        default=None, description="False: never reviewed; the last look is a decision"
    )
    every_days: int | None = Field(default=None, description="`reviews.every_days`, as used")
    note: NextReviewNote | None = Field(default=None, description="Set when unavailable")
    notes: list[str] = Field(
        default_factory=list[str],
        description="What couldn't be checked (filings unread, moves that couldn't be judged):"
        " a trigger it hides may make the review due sooner",
    )


class NextReviewsResponse(ApiResponse):
    session: date | None = Field(description="The session the check is for (the clock's)")
    processed_through: date | None = Field(
        description="The fund's last processed session; a review run first brings it to `session`"
    )
    reviews: list[NextReview] = Field(description="One per holding, by ticker")
    notes: list[str] = Field(default_factory=list[str])


class DebateOrder(_Model):
    """The order a decided debate placed with the paper broker, as the broker stored it."""

    id: str = Field(description="The order's id (`orders.id`)")
    fill_session: date = Field(
        description="The session whose close it fills at, by the broker's rule: the first "
        "session after the later of the session it was placed after and the decision date. Live, "
        "when that session isn't in the build yet, it fills at the first real session on or "
        "after it."
    )


class DebateSummary(_Model):
    id: str = Field(description="The proposal id")
    ticker: str
    status: DebateStatus
    created_at: datetime
    kind: DebateKind = Field(
        default=DebateKind.PROPOSAL,
        description="`review`: a holding review (WT-66), where no action is a hold. A debate "
        "stored before WT-66 is a proposal.",
    )


class Debate(DebateSummary):
    proposal: Proposal
    turns: list[AgentTurn]
    checks: list[LimitCheck]
    decision: Decision | None
    triggers: list[ReviewTrigger] = Field(
        default_factory=list[ReviewTrigger],
        description="Why a review was due, as stored when it opened. Empty for a proposal.",
    )
    order: DebateOrder | None = Field(
        default=None,
        description="The order the decision placed. Null until decided, and null when nothing "
        "was ordered: no action, a hold, a block, a rejection, or an order the broker refused.",
    )
    report_build_id: str | None = Field(
        default=None,
        description="The build the debate's figures came from: the build of the research report "
        "the agents read, not the current build (the response's `build_id`). Null when the "
        "debate names no report.",
    )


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
