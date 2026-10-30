"""Price-tier inputs: the primary ticker's `price_stats` row and the share count for market cap.

Null reasons, in order: no listed ticker or no bars (MISSING_INPUT); the ticker's last bar is more
than `price_stale_days` before the build's price date (STALE_DATA); too few sessions
(INSUFFICIENT_HISTORY, WT-02's `Windows.required()`); a missing volume in the ADV window
(MISSING_INPUT).
"""

from datetime import date

import polars as pl

from glint.contracts.enums import LineItem, NoteCode
from glint.financials.concepts import load_concepts
from glint.ingest.prices.splits import SplitIndex
from glint.ingest.prices.stats import DEFAULT_WINDOWS
from glint.metrics.core import In, Info
from glint.metrics.inputs import SHARES_NOW
from glint.metrics.params import Params

C = NoteCode
NEED = DEFAULT_WINDOWS.required()


def _s(e: pl.Expr) -> pl.Expr:
    return e.cast(pl.String)


def price_stale(p: Params) -> pl.Expr:
    return (pl.col("as_of_prices") - pl.col("price_as_of")).dt.total_days() > p.price_stale_days


def price_in(stat: str, p: Params, label: str | None = None) -> In:
    """A `price_stats` column of the primary ticker, with its null reason."""
    label = label or stat
    stale = price_stale(p)
    need = NEED[stat]
    no_ticker = pl.col("primary_ticker").is_null()
    not_common = pl.col("listing_kind").is_in(["preferred", "other"])
    no_bars = pl.col("price_as_of").is_null()
    short = pl.col("history_days") < need
    code = (
        pl.when(no_ticker).then(pl.lit(C.MISSING_INPUT.value))
        .when(not_common).then(pl.lit(C.MISSING_INPUT.value))
        .when(no_bars).then(pl.lit(C.MISSING_INPUT.value))
        .when(stale).then(pl.lit(C.STALE_DATA.value))
        .when(short).then(pl.lit(C.INSUFFICIENT_HISTORY.value))
        .otherwise(pl.lit(C.MISSING_INPUT.value))
    )  # fmt: skip
    days_old = (pl.col("as_of_prices") - pl.col("price_as_of")).dt.total_days()
    message = (
        pl.when(no_ticker).then(pl.lit(f"{label}: no listed ticker"))
        .when(not_common).then(pl.format(
            f"{label}: no common share listing (only {{}} {{}})",
            pl.when(pl.col("listing_kind") == "preferred").then(pl.lit("preferred"))
            .otherwise(pl.lit("non-common")), "primary_ticker"))
        .when(no_bars).then(pl.format(f"{label}: no price bars for {{}}", "primary_ticker"))
        .when(stale).then(pl.format(
            f"{label}: last close of {{}} is from {{}}, {{}} days before the build's price "
            "date {}",
            "primary_ticker", _s(pl.col("price_as_of")), days_old, _s(pl.col("as_of_prices"))))
        .when(short).then(pl.format(
            f"{label} needs {need} sessions of prices; {{}} has {{}}",
            "primary_ticker", "history_days"))
        .otherwise(pl.format(f"{label}: volume missing in the last {need} sessions of {{}}",
                             "primary_ticker"))
    )  # fmt: skip
    value = pl.when(stale | not_common).then(None).otherwise(pl.col(f"px__{stat}"))
    return In(label, value, code, message, pl.lit(False))


def shares_stale() -> pl.Expr:
    """The share count predates the latest balance sheet by more than WT-03's limit."""
    days = load_concepts().params.shares_stale_days
    return (pl.col("mrq_end") - pl.col("shares_as_of")).dt.total_days() > days


def shares_in() -> tuple[In, Info]:
    """Shares outstanding for market cap (§4.3 rules 11–12), adjusted for splits between the
    count's date and the price date. The Info notes the adjustment (DERIVED_INPUT)."""
    raw = pl.col("shares_outstanding__now")
    stale = shares_stale()
    value = pl.when(stale).then(None).otherwise(raw * pl.col("split_ratio").fill_null(1.0))
    code = (
        pl.when(raw.is_null()).then(pl.lit(C.MISSING_INPUT.value))
        .otherwise(pl.lit(C.STALE_DATA.value))
    )  # fmt: skip
    message = (
        pl.when(raw.is_null())
        .then(pl.lit("shares_outstanding: no cover-page, balance-sheet or diluted count"))
        .otherwise(pl.format(
            "shares_outstanding: latest count is from {}, more than a year before the latest "
            "balance sheet ({})", _s(pl.col("shares_as_of")), _s(pl.col("mrq_end"))))
    )  # fmt: skip
    shares = In(
        "shares_outstanding",
        value,
        code,
        message,
        pl.col("shares_outstanding__now__d").fill_null(False),
        item=LineItem.SHARES_OUTSTANDING,
        slot=SHARES_NOW,
    )
    split = Info(
        pl.col("split_ratio").is_not_null(),
        C.DERIVED_INPUT,
        pl.format(
            "shares_outstanding × {} for a split between the share count ({}) and the price ({})",
            pl.col("split_ratio").round(6),
            _s(pl.col("shares_as_of")),
            _s(pl.col("price_as_of")),
        ),
    )
    return shares, split


def add_split_ratios(frame: pl.DataFrame, splits: pl.DataFrame) -> pl.DataFrame:
    """`split_ratio`: product of splits effective in (shares_as_of, price_as_of] for the primary
    ticker (WT-02's `split_between`), or null when there were none."""
    index = SplitIndex(splits)
    ratios: list[float | None] = []
    for ticker, d1, d2 in frame.select("primary_ticker", "shares_as_of", "price_as_of").iter_rows():
        ok = isinstance(ticker, str) and isinstance(d1, date) and isinstance(d2, date)
        ratios.append(index.split_between(str(ticker), d1, d2) if ok else None)
    return frame.with_columns(pl.Series("split_ratio", ratios, dtype=pl.Float64))
