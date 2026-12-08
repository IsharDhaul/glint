"""Earnings-call bodies (PLAN.md §4.6, §4.7; built in WT-28, WT-30).

Transcripts take the shape a vendor would deliver, so real ones later need one adapter. Today
every call is fictional: `fictional` is always true and there is no CIK or ticker (principle 13).
"""

from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from glint.contracts.api import ApiResponse, CellNote
from glint.contracts.enums import AnswerLabel, CallSection, ParticipantSide

FICTIONAL_ID_PREFIX = "fict-"


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Participant(_Model):
    name: str
    role: str
    side: ParticipantSide


class Segment(_Model):
    order: int
    section: CallSection
    speaker: str
    text: str


class CallSummary(_Model):
    id: str = Field(description="e.g. fict-03-2026q3")
    company_id: str = Field(description="e.g. fict-03; never a CIK")
    company_name: str
    quarter: str = Field(description="e.g. 2026Q3")
    call_date: date
    fictional: Literal[True] = True


class Call(CallSummary):
    participants: list[Participant]
    segments: list[Segment]


class CallListResponse(ApiResponse):
    calls: list[CallSummary]


class CallResponse(ApiResponse):
    call: Call


class EvidenceSpan(_Model):
    segment_order: int
    start: int = Field(description="Character offset in the segment's text")
    end: int
    text: str = Field(description="Verbatim; equals segment.text[start:end]")
    feature: str


class StressFeature(_Model):
    name: str
    section: CallSection | None
    rate_per_1000: float | None
    percentile: float | None = Field(description="Against the company's earlier calls, 0–1")
    note: CellNote | None = Field(
        description="Why rate or percentile is null, e.g. INSUFFICIENT_HISTORY (< 4 calls)"
    )


class QuestionLabel(_Model):
    """One analyst question, classified (WT-30)."""

    question_order: int
    answer_order: int
    label: AnswerLabel
    span: EvidenceSpan


class StressRead(_Model):
    call_id: str
    detector_version: str
    features: list[StressFeature]
    evidence: list[EvidenceSpan]
    questions: list[QuestionLabel] = Field(default_factory=list[QuestionLabel])
    non_answer_rate: float | None = Field(
        description="Deflected questions ÷ questions, from the call's saved labels (WT-30); "
        "null with `non_answer_note`"
    )
    non_answer_note: CellNote | None = Field(
        default=None,
        description="Why `non_answer_rate` is null: NOT_CLASSIFIED (no saved labels), "
        "NO_QUESTIONS, or PARTIAL_LABELS (labels for some questions only); null when it is set",
    )
    history_calls: int
    agent_visible: Literal[False] = Field(
        default=False, description="Agents never see a stress score (PLAN.md D9)"
    )
    fictional: Literal[True] = True


class StressResponse(ApiResponse):
    read: StressRead
