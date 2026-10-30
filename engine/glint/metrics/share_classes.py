"""Manual multi-class share counts from `config/share_classes.yaml` (WT-01's file, read only;
§4.3 rule 11). Used when companyfacts has no usable single total (Berkshire).

Market cap for such a company = Σ class shares × that class's own unadjusted close, each class's
shares adjusted for splits between its `as_of` and its price date. Any class without bars makes the
cell MISSING_INPUT; the oldest class price drives STALE_DATA.
"""

from collections.abc import Mapping
from datetime import date
from pathlib import Path

import polars as pl
import yaml
from pydantic import BaseModel, ConfigDict, Field

from glint.core.settings import REPO_ROOT
from glint.ingest.prices.splits import SplitIndex

SHARE_CLASSES_PATH = REPO_ROOT / "config" / "share_classes.yaml"


class ShareClass(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    ticker: str
    shares_outstanding: float = Field(gt=0)
    as_of: date
    accn: str
    conversion_ratio: float = Field(gt=0)
    reason: str


class ShareClassEntry(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    cik: str
    name: str
    source: str
    keyed_by: str
    classes: list[ShareClass] = Field(min_length=2)


class _File(BaseModel):
    model_config = ConfigDict(extra="forbid")

    companies: list[ShareClassEntry]


def load_share_classes(path: Path = SHARE_CLASSES_PATH) -> dict[str, ShareClassEntry]:
    parsed = _File.model_validate(yaml.safe_load(path.read_text()))
    return {e.cik: e for e in parsed.companies}


SC_SCHEMA = {
    "cik": pl.String,
    "sc_mcap": pl.Float64,
    "sc_price_as_of": pl.Date,
    "sc_missing": pl.String,
    "sc_note": pl.String,
}


def with_share_classes(
    frame: pl.DataFrame,
    entries: Mapping[str, ShareClassEntry],
    stats: pl.DataFrame,
    splits: pl.DataFrame,
) -> pl.DataFrame:
    """Adds `has_share_classes`, `sc_mcap`, `sc_price_as_of` (oldest class price date),
    `sc_missing` (first class without a price) and `sc_note`."""
    closes = {
        t: (c, d)
        for t, c, d in stats.select("ticker", "close", "as_of").iter_rows()
        if c is not None
    }
    index = SplitIndex(splits)
    rows: list[dict[str, object]] = []
    for cik, e in sorted(entries.items()):
        total, oldest, missing = 0.0, None, None
        parts: list[str] = []
        for c in e.classes:
            if c.ticker not in closes:
                missing = missing or c.ticker
                continue
            close, day = closes[c.ticker]
            ratio = index.split_between(c.ticker, c.as_of, day)
            shares = c.shares_outstanding * (ratio or 1.0)
            total += shares * close
            oldest = day if oldest is None else min(oldest, day)
            split = f" × {ratio:g} split" if ratio else ""
            parts.append(f"{c.ticker} {c.shares_outstanding:,.0f}{split} × {close:,.2f}")
        rows.append({
            "cik": cik,
            "sc_mcap": None if missing else total,
            "sc_price_as_of": oldest,
            "sc_missing": missing,
            "sc_note": "share classes from config/share_classes.yaml "
                       f"({e.source}): " + " + ".join(parts),
        })  # fmt: skip
    sc = pl.DataFrame(rows, schema=SC_SCHEMA)
    return frame.join(sc, on="cik", how="left").with_columns(
        pl.col("cik").is_in(list(entries)).alias("has_share_classes")
    )
