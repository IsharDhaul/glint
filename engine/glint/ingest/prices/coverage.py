"""How much of the listed universe has a price, and which symbols don't line up.

The universe here is SEC's `company_tickers_exchange.json` for NYSE / Nasdaq / NYSE American, read
from the newest `GLINT_RAW_DIR/sec/<date>/` folder that WT-01's downloader writes. Symbols are
compared in canonical form (`BRK.B`).
"""

import re
from collections import Counter
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

import orjson
import polars as pl

from glint.core.paths import Paths
from glint.fixtures.sec import LISTED_EXCHANGES, parse_tickers_exchange
from glint.ingest.prices.symbols import canonical_from_sec

TICKERS_FILE = "company_tickers_exchange.json"
TOP_EXTRA = 50
_DATED_DIR = re.compile(r"^\d{4}-\d{2}-\d{2}$")


@dataclass(frozen=True)
class UniverseTicker:
    ticker: str
    exchange: str


def universe_from_tickers_doc(doc: dict[str, Any]) -> list[UniverseTicker]:
    seen: dict[str, UniverseTicker] = {}
    for row in parse_tickers_exchange(doc):
        if row.exchange in LISTED_EXCHANGES:
            t = canonical_from_sec(row.ticker)
            seen.setdefault(t, UniverseTicker(t, row.exchange))
    return sorted(seen.values(), key=lambda u: u.ticker)


def find_tickers_file(paths: Paths) -> Path | None:
    sec = paths.sec_raw
    if not sec.exists():
        return None
    dated = sorted((d for d in sec.iterdir() if _DATED_DIR.match(d.name)), reverse=True)
    return next((d / TICKERS_FILE for d in dated if (d / TICKERS_FILE).exists()), None)


def load_universe(paths: Paths) -> tuple[list[UniverseTicker], Path] | None:
    path = find_tickers_file(paths)
    if path is None:
        return None
    return universe_from_tickers_doc(orjson.loads(path.read_bytes())), path


def coverage_report(
    universe: list[UniverseTicker], bars: pl.DataFrame, day: date, *, source: str = ""
) -> dict[str, Any]:
    """`bars`: one date's bars (ticker, close, volume). Pure; the caller writes the result."""
    priced = set(bars["ticker"].to_list())
    by_exchange: dict[str, dict[str, int]] = {}
    totals: Counter[str] = Counter()
    hits: Counter[str] = Counter()
    for u in universe:
        totals[u.exchange] += 1
        hits[u.exchange] += u.ticker in priced
    for ex in sorted(totals):
        by_exchange[ex] = {"universe": totals[ex], "priced": hits[ex]}
    universe_set = {u.ticker for u in universe}
    missing = sorted(universe_set - priced)
    extra = (
        bars.filter(~pl.col("ticker").is_in(sorted(universe_set)))
        .with_columns((pl.col("close") * pl.col("volume")).alias("dollar_volume"))
        .sort(["dollar_volume", "ticker"], descending=[True, False], nulls_last=True)
        .head(TOP_EXTRA)
    )
    n = len(universe_set)
    return {
        "date": day.isoformat(),
        "universe_source": source,
        "universe_tickers": n,
        "priced": n - len(missing),
        "coverage": (n - len(missing)) / n if n else None,
        "by_exchange": by_exchange,
        "universe_without_price": missing,
        "prices_not_in_universe_top50": [
            {"ticker": t, "dollar_volume": dv}
            for t, dv in extra.select("ticker", "dollar_volume").rows()
        ],
        "prices_not_in_universe_count": bars.height - (n - len(missing)),
    }
