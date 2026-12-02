"""`/api/prices/{ticker}` body (PLAN.md §4.7; built in WT-20). Bars and splits from the build."""

import datetime as dt

from pydantic import BaseModel, ConfigDict, Field

from glint.contracts.api import ApiResponse


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class PriceBar(_Model):
    date: dt.date
    open: float | None
    high: float | None
    low: float | None
    close: float
    volume: float | None
    vwap: float | None


class PriceSplit(_Model):
    execution_date: dt.date
    split_from: float
    split_to: float


class PricesResponse(ApiResponse):
    ticker: str
    as_of: dt.date | None = Field(description="Last session in the build")
    adjusted: bool = Field(default=False, description="Bars are unadjusted; splits say how")
    bars: list[PriceBar]
    splits: list[PriceSplit]
