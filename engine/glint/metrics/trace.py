"""One company's metrics recomputed from a build's tables by the stage's own functions, for
`glint metrics --explain` and `GET /api/companies/{ticker}/metrics/{metric}/explain`.

The build keeps each value but not the frame it came from (period ends per slot, the inputs), so
both recompute the company. The raw side inputs (`load_side_inputs`) come from `paths`; a caller
compares the result with the stored value and says so when they differ."""

from dataclasses import dataclass

import duckdb
import polars as pl

from glint.contracts.metrics import MetricRegistry
from glint.core.paths import Paths
from glint.financials.concepts import load_concepts
from glint.flags.engine import load_rules
from glint.metrics.io import read_sql
from glint.metrics.params import Params
from glint.metrics.share_classes import load_share_classes
from glint.metrics.stage import load_side_inputs, run_metrics


@dataclass(frozen=True)
class Recomputed:
    frame: pl.DataFrame  # one row: the company's metric frame
    fin: pl.DataFrame  # the company's `financials` rows


def recompute(
    con: duckdb.DuckDBPyConnection, paths: Paths, cik: str, registry: MetricRegistry, p: Params
) -> Recomputed:
    """Raises FileNotFoundError when the raw files the build was made from are gone."""
    companies = read_sql(con, "SELECT * FROM companies WHERE cik = ?", [cik])
    fin = read_sql(con, "SELECT * FROM financials WHERE cik = ?", [cik])
    tickers = companies["tickers"][0].to_list()
    stats = read_sql(con, "SELECT * FROM price_stats WHERE list_contains(?, ticker)", [tickers])
    side = load_side_inputs(con, paths, companies)
    out = run_metrics(
        side["companies"], fin, stats, side["splits"],
        as_of_fundamentals=side["as_of_fundamentals"], as_of_prices=side["as_of_prices"],
        share_classes=load_share_classes(), registry=registry, params=p,
        concepts=load_concepts(), flag_cfg=load_rules(),
    )  # fmt: skip
    return Recomputed(out.frame, fin)


def same_value(stored: object, recomputed: object) -> bool:
    """Exact, as `glint metrics --explain` compares: both null, or equal."""
    if stored is None or recomputed is None:
        return stored is None and recomputed is None
    return stored == recomputed
