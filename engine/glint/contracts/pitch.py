"""Pitch bodies (PLAN.md §4.7; built in WT-32). Numbers come from the digest; sizing from the
limit checker, never the model."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from glint.contracts.api import ApiResponse
from glint.contracts.enums import Direction, PitchNoteCode


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class PitchRequest(_Model):
    report_id: str
    direction: Direction


class PitchNote(_Model):
    """Why a section has no words, as `CellNote` says why a cell has no value."""

    code: PitchNoteCode
    message: str


class PitchSection(_Model):
    key: str = Field(
        description="thesis, variant_view, valuation, catalysts, risks, change_our_mind, sizing"
    )
    title: str
    text: str | None = Field(description="Prose; null (marked empty) without a model")
    claim_ids: list[str]
    note: PitchNote | None = Field(
        default=None,
        description="Why a section the model writes (thesis, variant view, catalysts, risks, "
        "what would change our mind) has no words. Null when it has words, for valuation and "
        "sizing (figures only by design), and for a pitch stored before the reason was kept.",
    )


class PitchSizing(_Model):
    max_size: float = Field(description="Largest weight passing every limit (fraction of NAV)")
    mandate_version: int
    fund_can_act: bool = Field(description="False for shorts in fund v1 (PLAN.md D5)")


class Pitch(_Model):
    id: str
    report_id: str
    ticker: str
    direction: Direction
    sections: list[PitchSection]
    sizing: PitchSizing | None
    prompt_version: str | None
    created_at: datetime


class PitchSummary(_Model):
    id: str
    report_id: str
    ticker: str
    direction: Direction
    created_at: datetime


class PitchResponse(ApiResponse):
    pitch: Pitch


class PitchListResponse(ApiResponse):
    pitches: list[PitchSummary]
