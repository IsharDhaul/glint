"""Valuation bodies (PLAN.md §4.7; built in WT-25). Code computes; assumptions are labelled."""

from datetime import date

from pydantic import BaseModel, ConfigDict, Field

from glint.contracts.api import ApiResponse, CellNote
from glint.contracts.enums import AssumptionSetter, Unit


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ValuationInput(_Model):
    """One input with its source, so every output lists where its numbers came from."""

    name: str = Field(description="e.g. fcf_ttm, diluted_shares, net_debt, price")
    value: float | None
    unit: Unit
    source: str = Field(description="Line item, metric id or price field")
    period_end: date | None
    accession: str | None
    note: CellNote | None = None


class CompsMetric(_Model):
    metric_id: str
    company_value: float | None
    median: float | None
    percentile: float | None = Field(description="Company's percentile among peers, 0–1")
    peer_count: int
    note: CellNote | None = None


class CompsPeer(_Model):
    ticker: str
    cik: str
    display_name: str | None
    values: dict[str, float | None]
    excluded_from_medians: list[str] = Field(
        default_factory=list[str], description="Metric ids left out (EXTREME_VALUE)"
    )


class CompsResponse(ApiResponse):
    ticker: str
    peer_rule: str = Field(description="How peers were chosen, in words")
    fallback: CellNote | None = Field(description="SMALL_PEER_GROUP when it fell back")
    peers: list[CompsPeer]
    metrics: list[CompsMetric]
    inputs: list[ValuationInput]


class DcfAssumptions(_Model):
    """Fractions. Allowed ranges come from config/valuation.yaml."""

    growth: float
    discount_rate: float
    terminal_growth: float
    years: int | None = Field(default=None, description="Explicit years; config default if null")


class DcfRequest(_Model):
    assumptions: DcfAssumptions
    set_by: AssumptionSetter = AssumptionSetter.PERSON


class DcfResult(_Model):
    value_per_share: float | None
    terminal_share: float | None = Field(description="Terminal value's share of the total")
    implied_growth: float | None = Field(description="Reverse DCF: growth today's price implies")
    note: CellNote | None = Field(description="n/m with a reason, e.g. negative free cash flow")


class DcfResponse(ApiResponse):
    ticker: str
    assumptions: DcfAssumptions
    set_by: AssumptionSetter
    result: DcfResult
    inputs: list[ValuationInput]


class AssumptionRange(_Model):
    """One assumption's configured default and the range a person may choose it from (fractions)."""

    default: float
    min: float
    max: float


class YearsRange(_Model):
    """Explicit years: the default is also the most a request may ask for."""

    default: int
    min: int
    max: int


class DcfConfigResponse(ApiResponse):
    """The DCF's defaults and allowed ranges, as `config/valuation.yaml` has them (principle 8), so
    the page limits its sliders to what the server will accept and never copies the numbers."""

    growth: AssumptionRange
    discount_rate: AssumptionRange
    terminal_growth: AssumptionRange
    years: YearsRange
    min_discount_minus_terminal: float = Field(
        description="Smallest allowed gap between the discount rate and terminal growth"
    )
