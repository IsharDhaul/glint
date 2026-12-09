"""Paper-fund bodies (PLAN.md §4.7; built in WT-22, WT-26). Paper only (principle 14).

`MandateLimits` is also the shape of `config/mandate.yaml`'s mandate: no defaults here, because
thresholds live in config (principle 8).
"""

import itertools
from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from glint.contracts.api import ApiResponse, CellNote
from glint.contracts.enums import (
    FundMode,
    LedgerEventType,
    LimitId,
    OrderSide,
    ScorecardBookId,
    ScorecardNoticeCode,
    Sector,
)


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


# --- The scorecard (WT-63; docs/nebula/NEBULA.md N1, N2) ---------------------------------------
# Computed on read from the ledger, the build's prices and the saved-screen runs in user.sqlite.
# Nothing here is stored. Every book but the fund is a shadow book: it starts at the fund's
# inception and moves forward with it, on the fund's rules (next-close fills, the mandate's
# slippage and commission, price return only). Never a backtest (PLAN.md §9.2).


class ScorecardSettings(_Model):
    """The shape of `config/scorecard.yaml` (thresholds live in config, principle 8). Echoed on
    every scorecard so the page can state its definitions (principle 2)."""

    top_n: int = Field(gt=0, description="Screen-only rules: names ranked 1..top_n enter")
    exit_rank: int = Field(
        gt=0, description="Screen-only rules: a holding ranked below this leaves"
    )
    rebalance_day: int = Field(
        ge=1,
        le=28,
        description="Equal-weight screen: rebalanced at the first session on or "
        "after this day of each month",
    )
    min_sessions: int = Field(
        gt=1, description="Daily returns needed before a Sharpe or Sortino ratio is shown"
    )
    too_early_matured_decisions: int = Field(
        gt=0, description='Below this many matured decisions the scorecard says "Too early to tell"'
    )
    too_early_days: int = Field(
        gt=0, description='Below this many days since inception: "Too early to tell"'
    )
    calibration_horizon_days: int = Field(
        gt=0,
        description="The outcome-review horizon a decision is judged at (one of "
        "`review_horizons_days` in config/agents.yaml)",
    )
    conviction_buckets: list[float] = Field(
        min_length=2, description="Bucket edges from 0 to 1, ascending: [0, 0.5, 1] is two buckets"
    )

    @model_validator(mode="after")
    def _consistent(self) -> "ScorecardSettings":
        if self.exit_rank < self.top_n:
            raise ValueError("exit_rank must be at least top_n")
        edges = self.conviction_buckets
        if edges[0] != 0 or edges[-1] != 1 or any(b <= a for a, b in itertools.pairwise(edges)):
            raise ValueError("conviction_buckets must rise strictly from 0 to 1")
        return self


ScoreUnit = Literal["frac", "usd", "sessions", "count", "x"]
"""frac: 0.15 = 15%; usd: dollars; sessions: trading sessions; count: a whole number; x: a ratio
(Sharpe, Sortino, Brier score)."""


class ScoreValue(_Model):
    """One scorecard figure with its definition. A null value always carries a note saying why
    (principle 3); nothing is filled in."""

    value: float | None
    unit: ScoreUnit
    definition: str = Field(description="Formula, inputs and period, in a sentence")
    note: CellNote | None = Field(default=None, description="Why value is null, when it is")

    @model_validator(mode="after")
    def _null_has_reason(self) -> "ScoreValue":
        if self.value is None and self.note is None:
            raise ValueError("a null scorecard value needs a note with its reason")
        return self


class ScorecardNotice(_Model):
    code: ScorecardNoticeCode
    message: str
    book: ScorecardBookId | None = Field(default=None, description="The book it is about, if one")


class BookPoint(_Model):
    session: date
    value: float = Field(description="The book's value at this session's close, in dollars")
    cash: float


class BookHolding(_Model):
    ticker: str
    cik: str | None
    weight: float | None = Field(description="Value ÷ book value at the latest session")
    rank: int | None = Field(default=None, description="Rank in the run it entered on, if ranked")
    notes: dict[str, CellNote] = Field(
        default_factory=dict[str, CellNote], description="Field name -> why it is null"
    )


class ShadowRunUse(_Model):
    """A stored saved-screen run a shadow book followed, and for which sessions. A run is used
    only at sessions on or after its own date (`run_at`, UTC): never before (N2)."""

    screen_id: str
    screen_name: str
    run_id: str
    build_id: str
    run_at: datetime
    first_session: date
    last_session: date
    sessions: int = Field(description="Sessions this run was the latest one usable")
    carried_forward: int = Field(
        description="Of those, sessions after the first: the run carried forward"
    )
    ranked: bool = Field(description="The run stored its rank order (USER_SCHEMA_VERSION 3)")


class ScorecardBook(_Model):
    id: ScorecardBookId
    label: str
    shadow: bool = Field(description="True for every book but the fund")
    start: date | None = Field(description="First session it held a position; null: never has")
    points: list[BookPoint]
    total_return: ScoreValue
    excess_return_vs_spy: ScoreValue
    volatility: ScoreValue
    sharpe: ScoreValue
    sharpe_standard_error: ScoreValue
    sortino: ScoreValue
    max_drawdown: ScoreValue
    weekly_turnover: ScoreValue
    holdings: list[BookHolding]
    runs: list[ShadowRunUse] = Field(
        default_factory=list[ShadowRunUse], description="Screen runs followed (screen books only)"
    )


class MonthCost(_Model):
    month: str = Field(pattern=r"^\d{4}-\d{2}$", description="YYYY-MM (UTC)")
    cost_usd: float
    calls: int


class ScorecardProcess(_Model):
    """How the fund decides, from its own rows: debates, decisions, fills, turns and model calls."""

    debates: dict[str, int] = Field(
        description="Debates by outcome: approved, resized, rejected, blocked, withheld, "
        "awaiting_decision, running (and no_action once WT-64 lands)"
    )
    decisions: int
    average_holding_sessions: ScoreValue
    orders_cut: ScoreValue
    withheld_turn_rate: ScoreValue
    cost_total: ScoreValue
    cost_per_decision: ScoreValue
    cost_by_month: list[MonthCost]


class CalibrationBucket(_Model):
    low: float
    high: float
    matured: int = Field(description="Decisions in this bucket with a review at the horizon")
    beat_spy: int
    share_beat_spy: ScoreValue


class Calibration(_Model):
    """Until WT-64: conviction buckets against the share of matured decisions that beat SPY,
    labelled "conviction is not a probability". After WT-64: the Brier score of `p_thesis`."""

    method: Literal["conviction_buckets", "brier"]
    label: str
    horizon_days: int
    matured: int
    buckets: list[CalibrationBucket]
    brier: ScoreValue | None = Field(default=None, description="Null until WT-64's p_thesis")
    brier_always_half: ScoreValue | None = Field(
        default=None, description="The Brier score of always answering 0.5, for comparison"
    )


class Scorecard(_Model):
    fund_id: str
    inception: date
    session: date | None = Field(description="Latest processed session")
    sessions: int = Field(description="Sessions from inception to `session`, both included")
    days: int = Field(description="Calendar days from inception to `session`")
    matured_decisions: int = Field(description="Decisions with a review at the horizon")
    settings: ScorecardSettings
    books: list[ScorecardBook]
    process: ScorecardProcess
    calibration: Calibration
    notices: list[ScorecardNotice]
    price_return_only: Literal[True] = True


class ScorecardResponse(ApiResponse):
    scorecard: Scorecard
