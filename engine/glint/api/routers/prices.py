"""`GET /api/prices/{ticker}` (WT-20): daily bars and splits from the build.

Bars are unadjusted, exactly as the build's `prices_daily` holds them; `splits` says how to adjust
them. A ticker resolves the way search does (`BRKB` finds `BRK.B`), and a benchmark from
`config/prices.yaml` (not a company) resolves to itself. Every listed class of a company has its
own bars (GOOG's are GOOG's, never GOOGL's).
"""

from datetime import date
from functools import cache
from typing import Annotated

from fastapi import APIRouter, Query

from glint.api.build import Build
from glint.api.deps import CurrentBuild
from glint.api.errors import ApiError
from glint.api.search import SearchIndex
from glint.contracts.api import ErrorCode
from glint.contracts.prices import PriceBar, PriceSplit, PricesResponse
from glint.pipeline.price_bars import load_prices_config

router = APIRouter(tags=["prices"])

BARS_SQL = (
    "SELECT date, open, high, low, close, volume, vwap FROM prices_daily"
    " WHERE ticker = ? AND date >= coalesce(?, DATE '0001-01-01')"
    " AND date <= coalesce(?, DATE '9999-12-31') ORDER BY date"
)
SPLITS_SQL = (
    "SELECT execution_date, split_from, split_to FROM price_splits"
    " WHERE ticker = ? ORDER BY execution_date"
)


@cache
def benchmarks() -> frozenset[str]:
    return frozenset(load_prices_config().benchmarks)


def _symbol(build: Build, ticker: str) -> str:
    """The ticker as the build stores it, or 404 UNKNOWN_TICKER."""
    wanted = ticker.strip().upper()
    found = build.cached("search", lambda b: SearchIndex.from_connection(b.cursor())).lookup(wanted)
    if found is not None:
        return found[1]
    if wanted in benchmarks():
        return wanted
    raise ApiError(404, ErrorCode.UNKNOWN_TICKER, f"No company or benchmark with ticker {ticker!r}")


def _as_of(build: Build) -> date | None:
    value = build.meta.get("as_of_prices")
    if value:
        return date.fromisoformat(value)
    row = build.cursor().execute("SELECT max(date) FROM prices_daily").fetchone()
    return row[0] if row else None


@router.get("/api/prices/{ticker}")
def get_prices(
    build: CurrentBuild,
    ticker: str,
    from_: Annotated[date | None, Query(alias="from")] = None,
    to: date | None = None,
) -> PricesResponse:
    """Unadjusted daily bars between `from` and `to` (inclusive; either may be left out), and
    every split the build has for the ticker, including ones outside the window, so bars can be
    put on one basis. `as_of` is the build's last session. A known ticker without bars returns
    an empty list: missing, never filled."""
    if from_ is not None and to is not None and from_ > to:
        raise ApiError(
            422, ErrorCode.INVALID_REQUEST, f"from ({from_}) is after to ({to})", ["query", "from"]
        )
    symbol = _symbol(build, ticker)
    cur = build.cursor()
    bars = [
        PriceBar(date=d, open=o, high=h, low=lo, close=c, volume=v, vwap=w)
        for d, o, h, lo, c, v, w in cur.execute(BARS_SQL, [symbol, from_, to]).fetchall()
    ]
    splits = [
        PriceSplit(execution_date=d, split_from=f, split_to=t)
        for d, f, t in cur.execute(SPLITS_SQL, [symbol]).fetchall()
    ]
    return PricesResponse(
        build_id=build.build_id, ticker=symbol, as_of=_as_of(build), bars=bars, splits=splits
    )
