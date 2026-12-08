"""Paper-fund bodies (PLAN.md §4.7; built in WT-22, WT-26). Paper only (principle 14).

`MandateLimits` is also the shape of `config/mandate.yaml`'s mandate: no defaults here, because
thresholds live in config (principle 8).
"""

from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from glint.contracts.api import ApiResponse, CellNote
from glint.contracts.enums import FundMode, LedgerEventType, LimitId, OrderSide, Sector


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class MandateLimits(_Model):
    """The hard limits. Fractions are fractions; a change is a new mandate version."""

    single_name_max: float = Field(gt=0, le=1, description="Largest weight in one name")
    sector_max: float = Field(gt=0, le=1, description="Largest weight in one Glint sector")
    cash_floor: float = Field(ge=0, lt=1, description="Smallest cash weight")
    order_max_adv_fraction: float = Field(
        gt=0, description="Order ≤ this share of 3-month average daily dollar volume"
    )
    daily_turnover_max: float = Field(gt=0, le=1, description="Traded value / NAV in a session")
    allow_shorts: bool
    stale_price_max_sessions: int | None = Field(
        ge=0, description="No trading on a close older than this many sessions; null: not set yet"
    )
    drawdown_brake: float = Field(lt=0, gt=-1, description="No new positions at or below this")
    slippage_bps: float = Field(ge=0)
    commission_per_order: float = Field(ge=0)


class LimitResult(_Model):
    limit: LimitId
    value: float | None
    threshold: float | None
    passed: bool
    sentence: str = Field(description='e.g. "Technology would be 37.7% against a 35% limit."')
    note: CellNote | None = Field(default=None, description="Why value is null, when it is")


class Mandate(_Model):
    fund_id: str
    version: int
    limits: MandateLimits
    created_at: datetime


class MandateResponse(ApiResponse):
    mandate: Mandate


class FundInitRequest(_Model):
    name: str = Field(min_length=1, max_length=80)
    starting_capital: float | None = Field(default=None, gt=0, description="Config default")


class Fund(_Model):
    id: str
    name: str
    inception: date
    starting_capital: float
    mode: FundMode
    mandate_version: int


class FundSummary(_Model):
    session: date | None
    nav: float | None
    cash: float | None
    drawdown: float | None
    return_since_inception: float | None
    spy_return_since_inception: float | None
    # Risk figures from `fund/risk.py` `report` over the NAV snapshots (contract 2026-12-08).
    cash_weight: float | None = Field(default=None, description="Cash ÷ NAV at `session`")
    volatility: float | None = Field(
        default=None,
        description="Sample standard deviation of daily NAV returns × √252; null (with a note) "
        "below `MIN_RETURNS` returns",
    )
    beta: float | None = Field(
        default=None,
        description="Sample covariance of daily fund and SPY returns ÷ sample variance of SPY's, "
        "over sessions with both; null (with a note) below `MIN_RETURNS` such pairs",
    )
    max_drawdown: float | None = Field(
        default=None, description="Worst NAV ÷ highest NAV so far − 1 since inception"
    )
    returns_used: int | None = Field(
        default=None, description="Daily NAV returns behind volatility; null with no NAV yet"
    )
    price_return_only: Literal[True] = True
    notes: dict[str, CellNote] = Field(
        default_factory=dict[str, CellNote], description="Field name -> why it is null"
    )


class FundResponse(ApiResponse):
    fund: Fund | None = Field(description="Null until `POST /api/fund/init`")
    summary: FundSummary | None


class Position(_Model):
    ticker: str
    cik: str
    sector: Sector | None
    quantity: float
    cost_basis: float
    close: float | None
    close_date: date | None
    value: float | None
    weight: float | None
    frozen: bool = Field(description="Stopped trading: held at its last close and flagged")
    notes: dict[str, CellNote] = Field(
        default_factory=dict[str, CellNote], description="Field name -> why it is null"
    )


class PositionsResponse(ApiResponse):
    session: date | None
    positions: list[Position]
    cash: float


class NavPoint(_Model):
    session: date
    nav: float
    cash: float
    positions_value: float
    spy_close: float | None
    drawdown: float
    notes: dict[str, CellNote] = Field(
        default_factory=dict[str, CellNote], description="Field name -> why it is null"
    )


class NavResponse(ApiResponse):
    points: list[NavPoint]
    price_return_only: Literal[True] = True


class LedgerEvent(_Model):
    seq: int
    event_type: LedgerEventType
    ref_kind: str | None
    ref_id: str | None
    session: date | None
    payload: dict[str, Any]
    prev_hash: str | None
    hash: str
    created_at: datetime


class LedgerResponse(ApiResponse):
    events: list[LedgerEvent]
    chain_verified: bool


# --- Broker shapes (the Broker protocol in glint.contracts.protocols) --------------------------


class OrderRequest(_Model):
    fund_id: str
    ticker: str
    side: OrderSide
    quantity: float = Field(gt=0)
    decision_id: str | None = None


class OrderAck(_Model):
    order_id: str
    session: date = Field(description="Fills at this session's close")
    accepted: bool
    reason: str | None = Field(description="Why it was rejected, e.g. no price")


class Fill(_Model):
    order_id: str
    ticker: str
    side: OrderSide
    quantity: float
    price: float
    session: date
