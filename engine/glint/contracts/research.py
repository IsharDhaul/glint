"""Research bodies (PLAN.md §4.7; built in WT-29). Every number in a report is a claim."""

from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field

from glint.contracts.api import ApiResponse
from glint.contracts.enums import Basis, ClaimSource, ReportMode, Unit
from glint.contracts.llm import GroundingResult, Job


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Claim(_Model):
    id: str
    key: str
    value: float
    unit: Unit
    source_kind: ClaimSource
    source_id: str
    basis: Basis | None
    period_end: date | None
    accession: str | None
    filed: date | None
    build_id: str


class ReportSection(_Model):
    key: str = Field(
        description="business, industry, numbers, valuation, bull, bear, risks, catalysts"
    )
    title: str
    text: str | None = Field(description="Narrative; null in the plain view")
    claim_ids: list[str]


class ResearchReport(_Model):
    id: str
    ticker: str
    cik: str
    build_id: str
    accessions: list[str]
    prompt_version: str | None
    mode: ReportMode
    plain_reason: str | None = Field(description="Why there's no narrative, when mode is plain")
    sections: list[ReportSection]
    claims: list[Claim]
    grounding: GroundingResult | None
    created_at: datetime


class ResearchRequest(_Model):
    no_llm: bool = False


class ResearchResponse(ApiResponse):
    report: ResearchReport | None = Field(description="Null when no report exists yet")


class ResearchJobResponse(ApiResponse):
    job: Job
