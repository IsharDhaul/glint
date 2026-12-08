"""A real (trimmed) build from the committed fixtures: SEC companyfacts + submissions for the
Appendix D tickers, and WT-02's recorded Massive bars (3 sessions, up to 2026-10-28). No network."""

import zipfile
from datetime import date
from pathlib import Path

import duckdb
import orjson
import polars as pl
import pytest

from glint.contracts.db import BUILD_TABLES, DB_SCHEMA_VERSION
from glint.contracts.metrics import load_registry
from glint.financials.build import build_financials
from glint.financials.concepts import load_concepts
from glint.fixtures.sec import FIXTURE_DIR, fixture_name
from glint.flags.engine import load_rules
from glint.ingest.prices.splits import adjust_for_splits
from glint.ingest.prices.stats import price_stats
from glint.ingest.sec.extract import extract_facts, load_whitelist
from glint.metrics.compute import SPLITS_SCHEMA
from glint.metrics.io import insert_frame, read_sql
from glint.metrics.params import load_params
from glint.metrics.share_classes import load_share_classes
from glint.metrics.stage import MetricsOutput, run_metrics, write_metrics
from glint.universe.build import build_companies
from glint.universe.predecessors import load_predecessors

MASSIVE = Path(__file__).parents[1] / "prices" / "fixtures" / "massive"
AS_OF = date(2026, 10, 29)
AS_OF_PRICES = date(2026, 10, 28)


def _bars() -> pl.DataFrame:
    rows: list[dict[str, object]] = []
    for f in sorted(MASSIVE.glob("grouped_*.json")):
        day = date.fromisoformat(f.stem.removeprefix("grouped_"))
        for r in orjson.loads(f.read_bytes())["results"]:
            rows.append({"ticker": r["T"], "date": day, "open": r["o"], "high": r["h"],
                         "low": r["l"], "close": r["c"], "volume": r["v"], "vwap": r.get("vw")})  # fmt: skip
    return pl.DataFrame(rows)


@pytest.fixture(scope="session")
def fixture_build(tmp_path_factory: pytest.TempPathFactory) -> tuple[MetricsOutput, pl.DataFrame]:
    folder = tmp_path_factory.mktemp("2026-10-29")
    manifest = orjson.loads((FIXTURE_DIR / "manifest.json").read_bytes())
    ciks = {f["ticker"]: f["cik"] for f in manifest["fixtures"]}
    with (
        zipfile.ZipFile(folder / "submissions.zip", "w") as subs,
        zipfile.ZipFile(folder / "companyfacts.zip", "w") as facts,
    ):
        for t, cik in ciks.items():
            name = fixture_name(t)
            subs.writestr(f"CIK{cik}.json", (FIXTURE_DIR / f"{name}.submissions.json").read_bytes())
            facts.writestr(
                f"CIK{cik}.json", (FIXTURE_DIR / f"{name}.companyfacts.json").read_bytes()
            )
    (folder / "company_tickers_exchange.json").write_bytes(
        (FIXTURE_DIR / "company_tickers_exchange.json").read_bytes()
    )
    extract_facts(folder / "companyfacts.zip", folder / "facts_raw", source_sha256="fixture",
                  whitelist=load_whitelist())  # fmt: skip
    companies = build_companies(folder, AS_OF)
    concepts = load_concepts()
    with duckdb.connect(str(folder / "build.duckdb")) as con:
        build_financials(folder / "facts_raw", companies, load_predecessors(), concepts, con=con)
        fin = read_sql(con, "SELECT * FROM financials ORDER BY cik, line_item, basis, period_end")
    splits = pl.DataFrame(schema=SPLITS_SCHEMA)
    stats = price_stats(adjust_for_splits(_bars(), splits, AS_OF_PRICES), AS_OF_PRICES).stats
    out = run_metrics(
        companies, fin, stats, splits,
        as_of_fundamentals=AS_OF, as_of_prices=AS_OF_PRICES,
        share_classes=load_share_classes(), registry=load_registry(), params=load_params(),
        concepts=concepts, flag_cfg=load_rules(),
    )  # fmt: skip
    return out, fin


@pytest.fixture
def build(fixture_build: tuple[MetricsOutput, pl.DataFrame], db_dir: Path) -> Path:
    """`fixture_build` written as a build at `db_dir/builds/fixture.duckdb` (build_meta says
    so, at this engine's schema), with the raw `companies.parquet` beside `db_dir`, for
    `glint metrics --explain` and the explain route."""
    out, fin = fixture_build
    raw = db_dir.parent / "raw" / "sec" / "2026-10-29"
    raw.mkdir(parents=True)
    out.frame.select("cik", "last_annual_form").write_parquet(raw / "companies.parquet")
    db = db_dir / "builds" / "fixture.duckdb"
    db.parent.mkdir(parents=True)
    with duckdb.connect(str(db)) as con:
        for ddl in BUILD_TABLES.values():
            con.execute(ddl)
        insert_frame(con, "companies", out.frame.select(
            "cik", "name", "tickers", "primary_ticker", "exchange", "sector", "kind",
            "is_foreign_filer", "is_reit", "has_facts", "taxonomy", "reporting_currency",
            "last_annual_date", "last_quarterly_date", "nt_filing_12m", "fy_end_changed",
        ))  # fmt: skip
        insert_frame(con, "financials", fin)
        insert_frame(con, "price_stats", out.frame.select(
            pl.col("primary_ticker").alias("ticker"), pl.col("price_as_of").alias("as_of"),
            *(pl.col(c).alias(c.removeprefix("px__")) for c in out.frame.columns
              if c.startswith("px__")), "history_days",
        ).drop_nulls("as_of").unique("ticker"))  # fmt: skip
        con.executemany("INSERT INTO build_meta VALUES (?, ?)",
                        [["as_of_fundamentals", "2026-10-29"], ["as_of_prices", "2026-10-28"],
                         ["build_id", "fixture"], ["db_schema_version", str(DB_SCHEMA_VERSION)]])  # fmt: skip
        write_metrics(con, out, load_registry().live())
    return db
