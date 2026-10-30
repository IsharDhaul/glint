"""Stage acceptance: one reason per null over the whole snapshot, determinism, write + archive."""

from datetime import date
from pathlib import Path

import duckdb
import polars as pl
from polars.testing import assert_frame_equal

from glint.contracts.db import BUILD_TABLES
from glint.contracts.enums import NON_NULL_NOTE_CODES
from glint.contracts.metrics import load_registry
from glint.core.paths import Paths
from glint.financials.concepts import load_concepts
from glint.flags.engine import load_rules
from glint.metrics.io import insert_frame, read_sql
from glint.metrics.params import load_params
from glint.metrics.share_classes import load_share_classes
from glint.metrics.stage import MetricsOutput, archive, run_metrics, write_metrics

INFO = {c.value for c in NON_NULL_NOTE_CODES}


def test_every_null_has_exactly_one_reason(
    fixture_build: tuple[MetricsOutput, pl.DataFrame],
) -> None:
    out = fixture_build[0]
    notes = out.notes
    assert notes.select("cik", "metric_id").is_duplicated().sum() == 0
    for m in load_registry().live():
        joined = out.snapshot.select("cik", m.id).join(
            notes.filter(pl.col("metric_id") == m.id), on="cik", how="left"
        )
        nulls = joined.filter(pl.col(m.id).is_null())
        assert nulls["code"].null_count() == 0, m.id
        assert not nulls["code"].is_in(list(INFO)).any(), m.id
        values = joined.filter(pl.col(m.id).is_not_null() & pl.col("code").is_not_null())
        assert values["code"].is_in(list(INFO)).all(), m.id


def test_same_inputs_same_snapshot(fixture_build: tuple[MetricsOutput, pl.DataFrame]) -> None:
    first, fin = fixture_build
    companies = first.frame.select(
        "cik", "name", "tickers", pl.col("primary_ticker_provisional").alias("primary_ticker"),
        "exchange", "sector", "kind", "is_foreign_filer", "is_reit", "has_facts", "taxonomy",
        "reporting_currency", "last_annual_date", "last_quarterly_date", "nt_filing_12m",
        "fy_end_changed", "last_annual_form",
    )  # fmt: skip
    stats = first.frame.select(
        pl.col("primary_ticker").alias("ticker"), pl.col("price_as_of").alias("as_of"),
        *(pl.col(c).alias(c.removeprefix("px__")) for c in first.frame.columns
          if c.startswith("px__")), "history_days",
    ).drop_nulls("as_of").unique("ticker")  # fmt: skip
    a = _run(companies, fin, stats)
    b = _run(companies.sample(fraction=1.0, shuffle=True, seed=3), fin.reverse(), stats.reverse())
    for name in ("snapshot", "notes", "history", "flags"):
        assert_frame_equal(getattr(a, name), getattr(b, name))


def _run(companies: pl.DataFrame, fin: pl.DataFrame, stats: pl.DataFrame) -> MetricsOutput:
    return run_metrics(
        companies, fin, stats, None,
        as_of_fundamentals=date(2026, 10, 29), as_of_prices=date(2026, 10, 28),
        share_classes=load_share_classes(), registry=load_registry(), params=load_params(),
        concepts=load_concepts(), flag_cfg=load_rules(),
    )  # fmt: skip


def test_write_and_archive(
    fixture_build: tuple[MetricsOutput, pl.DataFrame], tmp_path: Path
) -> None:
    out = fixture_build[0]
    db = tmp_path / "b.duckdb"
    live = load_registry().live()
    with duckdb.connect(str(db)) as con:
        con.execute(BUILD_TABLES["companies"])
        insert_frame(con, "companies", out.frame.select(
            "cik", "name", "tickers", pl.col("primary_ticker_provisional").alias("primary_ticker"),
            "exchange", "sector", "kind", "is_foreign_filer", "is_reit", "has_facts",
            "nt_filing_12m", "fy_end_changed",
        ))  # fmt: skip
        counts = write_metrics(con, out, live)
        stored = read_sql(con, "SELECT * FROM metrics_snapshot ORDER BY cik")
        primary = read_sql(con, "SELECT cik, primary_ticker FROM companies ORDER BY cik")
    assert counts["metrics_snapshot"] == out.snapshot.height
    assert_frame_equal(stored, out.snapshot, check_dtypes=False)
    assert_frame_equal(primary, out.primary.sort("cik"))
    paths = Paths(raw_dir=tmp_path / "raw", db_dir=tmp_path / "data")
    folder = archive(out, paths, date(2026, 10, 29))
    assert folder == tmp_path / "raw" / "snapshots" / "date=2026-10-29"
    assert sorted(p.name for p in folder.iterdir()) == [
        "flags.parquet", "metric_history.parquet", "metric_notes.parquet",
        "metrics_snapshot.parquet",
    ]  # fmt: skip
    assert_frame_equal(pl.read_parquet(folder / "metrics_snapshot.parquet"), out.snapshot)
    archive(out, paths, date(2026, 10, 29))  # a rerun replaces the same date
    assert not (folder.parent / "date=2026-10-29.tmp").exists()
