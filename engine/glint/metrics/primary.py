"""Final `primary_ticker` (WT-06 step 1): the common share class with the highest
`avg_dollar_volume_3m`. Pure polars.

Candidates are the company's tickers that are common listings (WT-02's `is_common_listing`, and not
a sibling's symbol plus W/U/R/P, WT-01's `is_derived`). Ties and missing volumes keep WT-01's
provisional choice, which comes first. A company with no priced candidate keeps it too.
"""

import re

import polars as pl

from glint.ingest.prices.symbols import is_common_listing
from glint.universe.tickers import is_derived


def _candidates(tickers: list[str], exchange: str | None) -> list[str]:
    symbols = {t.upper() for t in tickers}
    return [t for t in tickers if is_common_listing(t, exchange) and not is_derived(t, symbols)]


def finalize_primary(companies: pl.DataFrame, stats: pl.DataFrame) -> pl.DataFrame:
    """`companies` with `primary_ticker` replaced and `primary_ticker_provisional` kept."""
    adv = dict(zip(stats["ticker"].to_list(), stats["avg_dollar_volume_3m"].to_list(), strict=True))
    picked: list[str | None] = []
    for tickers, exchange, provisional in companies.select(
        "tickers", "exchange", "primary_ticker"
    ).iter_rows():
        cands = _candidates(list(tickers or []), exchange)
        if provisional in cands:  # provisional first, so it wins ties
            cands = [provisional, *(t for t in cands if t != provisional)]
        priced = [(t, adv[t]) for t in cands if adv.get(t) is not None]
        if not priced:
            picked.append(provisional)
            continue
        best = max(v for _, v in priced)
        picked.append(next(t for t, v in priced if v == best))
    return companies.with_columns(
        pl.col("primary_ticker").alias("primary_ticker_provisional"),
        pl.Series("primary_ticker", picked, dtype=pl.String),
    )


PREFERRED = re.compile(r"\.P[A-Z]?$")


def listing_kind(ticker: str | None, siblings: list[str], exchange: str | None) -> str | None:
    """'common', 'preferred' or 'other' for the primary ticker (price metrics need 'common')."""
    if ticker is None:
        return None
    if ticker in _candidates(siblings or [ticker], exchange):
        return "common"
    return "preferred" if PREFERRED.search(ticker) else "other"


def with_listing_kind(frame: pl.DataFrame) -> pl.DataFrame:
    kinds = [
        listing_kind(t, list(ts or []), e)
        for t, ts, e in frame.select("primary_ticker", "tickers", "exchange").iter_rows()
    ]
    return frame.with_columns(pl.Series("listing_kind", kinds, dtype=pl.String))
