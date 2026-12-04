"""Daily bars and splits in the build (WT-20, PLAN.md D17).

Charts, comparisons and the fund's NAV read `prices_daily` and `price_splits` from the same build
as every other number, so one `build_id` covers them all. This module decides *what* is copied;
the `price_bars` stage in `stages.py` runs it.

- **Tickers:** every listed ticker of every company in the build (`companies.tickers`, which
  always holds the primary ticker the metrics stage settles on), plus the benchmarks in
  `config/prices.yaml` (they aren't companies).
- **Bars:** unadjusted, exactly as the raw store holds them, read through `PriceStore.read_bars`,
  which follows `config/ticker_changes.yaml` (a renamed company's history arrives under its
  current symbol). Every session on disk up to the build's price as-of date (the newest
  `price_stats.as_of`), so the bars and the price-tier metrics come from the same sessions.
- **Splits:** `PriceStore.load_splits` (same-day legs netted by `store.net_same_day`), for the
  copied tickers, up to the same as-of date. A split announced for a later session isn't in the
  build: no bar in it is affected yet.
"""

from dataclasses import dataclass
from datetime import date
from pathlib import Path

import polars as pl
import yaml
from pydantic import BaseModel, ConfigDict, field_validator

from glint.core.settings import REPO_ROOT
from glint.ingest.prices.store import BARS_SCHEMA, PriceStore

PRICES_CONFIG = REPO_ROOT / "config" / "prices.yaml"

SPLIT_COLUMNS = ("ticker", "execution_date", "split_from", "split_to")
"""`price_splits` columns (the raw store also keeps `adjustment_type`; the build doesn't)."""


class PricesConfig(BaseModel):
    """`config/prices.yaml`."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    benchmarks: tuple[str, ...]

    @field_validator("benchmarks")
    @classmethod
    def _canonical(cls, v: tuple[str, ...]) -> tuple[str, ...]:
        out = tuple(t.strip().upper() for t in v)
        if any(not t for t in out):
            raise ValueError("a benchmark ticker is blank")
        if len(set(out)) != len(out):
            raise ValueError(f"benchmarks repeat a ticker: {list(out)}")
        return out


def load_prices_config(path: Path = PRICES_CONFIG) -> PricesConfig:
    return PricesConfig.model_validate(yaml.safe_load(path.read_text()))


@dataclass(frozen=True)
class BarsCopy:
    bars: pl.DataFrame  # prices_daily rows, sorted by ticker then date
    splits: pl.DataFrame  # price_splits rows, sorted by ticker then execution date
    wanted: list[str]  # tickers asked for (primaries + benchmarks), sorted
    without_bars: list[str]  # of those, the ones with no bar on or before as_of


def bars_for_build(store: PriceStore, tickers: list[str], as_of: date) -> BarsCopy:
    """What the build carries for `tickers`: bars and netted splits up to `as_of`. Reads only."""
    wanted = sorted(set(tickers))
    bars = store.read_bars(tickers=wanted, end=as_of).select(list(BARS_SCHEMA))
    splits = (
        store.load_splits()
        .filter(pl.col("ticker").is_in(wanted) & (pl.col("execution_date") <= as_of))
        .select(SPLIT_COLUMNS)
        .sort(["ticker", "execution_date"])
    )
    have = set(bars["ticker"].unique().to_list())
    return BarsCopy(bars, splits, wanted, [t for t in wanted if t not in have])
