"""Synthetic daily bars and splits for the synthetic build (WT-20), so charts work in mock mode.

Like everything synthetic, the bars are made up and the build says so (`synthetic: true`). Each
company's path is tied to the synthetic metrics it already has, so a chart never contradicts the
numbers beside it:

- the last close is the company's `price` metric;
- the close one year earlier (252 sessions back) is `price / (1 + return_12m)`;
- daily moves have the company's `volatility_1y`;
- volume is the `avg_dollar_volume_3m` metric divided by the close, with some noise.

The path between the two ends is a Brownian bridge on log price. Every `SPLIT_EVERY`-th company
had a split in the middle of the window (alternately 2-for-1 and 1-for-10 reverse); its bars
before the split are unadjusted, as the real store's are. The benchmarks in `config/prices.yaml`
get paths of their own. Deterministic: each series' random draws are seeded from its ticker alone
(Python's `random`, stable across versions); the arithmetic runs in polars.
"""

import math
import random
from dataclasses import dataclass
from datetime import date, timedelta

import polars as pl

from glint.ingest.prices.store import BARS_SCHEMA
from glint.pipeline.price_bars import SPLIT_COLUMNS

SESSIONS = 253
"""Sessions per series: a year of returns (252) plus the starting close."""
YEAR = 252
SPLIT_EVERY = 97
BENCHMARK_SHAPE = (480.0, 0.12, 0.16, 3e10)  # last close, 12-month return, volatility, $ volume
DEFAULT_VOLATILITY = 0.38
DEFAULT_DOLLAR_VOLUME = 5e6
DRAWS = 4  # uniforms per bar: two Box-Muller pairs (step, open gap, high/low wiggle, volume)


@dataclass(frozen=True)
class SeriesSpec:
    """What one series must agree with. None: the metric is null, so the series picks its own."""

    ticker: str
    seq: int  # 0 for benchmarks (never split)
    close: float | None
    return_12m: float | None
    volatility: float | None
    dollar_volume: float | None


def sessions(end: date, n: int = SESSIONS) -> list[date]:
    """The `n` weekdays ending at `end` (or the weekday before it), oldest first."""
    out: list[date] = []
    day = end
    while len(out) < n:
        if day.weekday() < 5:
            out.append(day)
        day -= timedelta(days=1)
    return out[::-1]


def split_for(spec: SeriesSpec) -> tuple[float, float] | None:
    """(split_from, split_to), or None. A 4-for-1 split is (1, 4)."""
    if spec.seq <= 0 or spec.seq % SPLIT_EVERY:
        return None
    return (10.0, 1.0) if spec.seq % (2 * SPLIT_EVERY) == 0 else (1.0, 2.0)


def _params(spec: SeriesSpec, n: int) -> tuple[dict[str, object], list[float]]:
    """One series' constants and its DRAWS * n uniforms, from a ticker-seeded generator."""
    rng = random.Random(f"glint-synthetic-bars:{spec.ticker}")
    end = spec.close if spec.close is not None else math.exp(rng.gauss(math.log(40), 1.0))
    ret = max(spec.return_12m if spec.return_12m is not None else rng.gauss(0.09, 0.4), -0.9)
    split = split_for(spec)
    params: dict[str, object] = {
        "ticker": spec.ticker,
        "end": end,
        "pinned": spec.close,  # the last close is exactly the price metric, when there is one
        "start": end / (1 + ret),
        "sigma": (spec.volatility or DEFAULT_VOLATILITY) / math.sqrt(YEAR),
        "dollar_volume": spec.dollar_volume or DEFAULT_DOLLAR_VOLUME,
        "split_at": n // 2 if split else n,
        "factor": split[1] / split[0] if split else 1.0,
    }
    return params, [1.0 - rng.random() for _ in range(DRAWS * n)]  # (0, 1]: log-safe


def build_frames(specs: list[SeriesSpec], end: date) -> tuple[pl.DataFrame, pl.DataFrame]:
    """prices_daily and price_splits rows for every spec, ending at `end`."""
    days = sessions(end)
    n = len(days)
    anchor, span = n - 1 - YEAR, YEAR  # the bridge runs from the close a year ago to the last
    params: list[dict[str, object]] = []
    columns: list[list[float]] = [[] for _ in range(DRAWS)]
    for spec in specs:
        p, u = _params(spec, n)
        params.append(p)
        for k in range(DRAWS):  # draw k of every bar is the k-th block of n uniforms
            columns[k].extend(u[k * n : (k + 1) * n])
    m = len(specs)
    wide = pl.DataFrame(
        {
            "s": pl.int_range(m, eager=True).repeat_by(n).explode(),
            "i": pl.Series([*range(n)] * m, dtype=pl.Int64),
            "date": pl.Series(days * m, dtype=pl.Date),
            **{f"u{k}": pl.Series(columns[k], dtype=pl.Float64) for k in range(DRAWS)},
        }
    )
    consts = pl.DataFrame(params).with_columns(pl.int_range(m).alias("s"))
    two_pi = 2 * math.pi
    r1 = (-2 * pl.col("u0").log()).sqrt()
    r2 = (-2 * pl.col("u2").log()).sqrt()
    i = pl.col("i")
    walk = pl.col("walk")
    df = (
        wide.join(consts, on="s", maintain_order="left")
        .with_columns(
            (r1 * (two_pi * pl.col("u1")).cos()).alias("z_step"),
            (r1 * (two_pi * pl.col("u1")).sin()).alias("z_open"),
            (r2 * (two_pi * pl.col("u3")).cos()).alias("z_wiggle"),
            (r2 * (two_pi * pl.col("u3")).sin()).alias("z_volume"),
        )
        .with_columns(
            pl.when(i == 0).then(0.0).otherwise(pl.col("z_step") * pl.col("sigma"))
            .cum_sum().over("s").alias("walk")
        )
        .with_columns(
            walk.filter(i == anchor).first().over("s").alias("walk_a"),
            walk.last().over("s").alias("walk_b"),
        )
        .with_columns(
            (
                pl.col("start").log()
                + (pl.col("end").log() - pl.col("start").log()) * (i - anchor) / span
                + walk - pl.col("walk_a")
                - (pl.col("walk_b") - pl.col("walk_a")) * (i - anchor) / span
            ).exp().alias("c")
        )
        .with_columns(pl.col("c").shift(1).over("s").fill_null(pl.col("c")).alias("prev"))
        .with_columns(
            (pl.col("prev") * (pl.col("z_open") * pl.col("sigma") / 3).exp()).alias("o"),
            (pl.col("z_wiggle") * pl.col("sigma") / 2).abs().alias("w"),
            pl.when(i < pl.col("split_at")).then(pl.col("factor")).otherwise(1.0).alias("adj"),
        )
        .with_columns(
            (pl.max_horizontal("o", "c") * (1 + pl.col("w"))).alias("h"),
            (pl.min_horizontal("o", "c") * (1 - pl.col("w"))).alias("l"),
            (pl.col("dollar_volume") / pl.col("c") * (0.3 * pl.col("z_volume")).exp()).alias("v"),
        )
        .with_columns(
            (pl.col(x) * pl.col("adj")).round(2).alias(x) for x in ("o", "h", "l", "c")
        )
        .with_columns(
            pl.when((i == n - 1) & pl.col("pinned").is_not_null())
            .then(pl.col("pinned")).otherwise(pl.col("c")).alias("c")
        )
        .with_columns(
            pl.max_horizontal("h", "c").alias("h"),
            pl.min_horizontal("l", "c").alias("l"),
            (pl.col("v") / pl.col("adj")).round(0).alias("v"),
        )
    )  # fmt: skip
    bars = df.select(
        "ticker",
        "date",
        pl.col("o").alias("open"),
        pl.col("h").alias("high"),
        pl.col("l").alias("low"),
        pl.col("c").alias("close"),
        pl.col("v").alias("volume"),
        ((pl.col("h") + pl.col("l") + pl.col("c")) / 3).round(4).alias("vwap"),
    ).cast(pl.Schema(BARS_SCHEMA))
    splits = pl.DataFrame(
        [
            (s.ticker, days[n // 2], *split)
            for s in specs
            if (split := split_for(s)) is not None
        ],
        schema={"ticker": pl.String, "execution_date": pl.Date, "split_from": pl.Float64,
                "split_to": pl.Float64},
        orient="row",
    ).select(SPLIT_COLUMNS)  # fmt: skip
    return bars.sort(["ticker", "date"]), splits.sort(["ticker", "execution_date"])


def benchmark_spec(ticker: str) -> SeriesSpec:
    close, ret, vol, dollar_volume = BENCHMARK_SHAPE
    return SeriesSpec(ticker, 0, close, ret, vol, dollar_volume)
