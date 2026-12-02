"""Model-layer bodies: usage, jobs, grounding (PLAN.md §4.5, §4.7; built in WT-21)."""

from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field

from glint.contracts.api import ApiResponse
from glint.contracts.enums import JobStatus


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class GroundingResult(_Model):
    """The grounding check on one model answer (principle 10)."""

    passed: bool
    attempts: int = Field(ge=1, le=2, description="One retry carrying the reason, then fallback")
    reasons: list[str] = Field(description="Why an attempt failed: an invented number, ticker…")
    fallback: bool = Field(description="True: the plain view was shown instead of the answer")


class UsageByPurpose(_Model):
    purpose: str
    calls: int
    cost_usd: float


class UsageResponse(ApiResponse):
    month: date = Field(description="First day of the month counted")
    spent_usd: float
    monthly_budget_usd: float
    run_budget_usd: float
    warn_fraction: float = Field(description="Warn at this share of the monthly budget")
    calls: int
    cache_hits: int
    by_purpose: list[UsageByPurpose]
    model_available: bool = Field(description="False without ANTHROPIC_API_KEY")


class Job(_Model):
    id: str
    kind: str
    status: JobStatus
    ref_kind: str | None
    ref_id: str | None
    error: str | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None


class JobResponse(ApiResponse):
    job: Job
