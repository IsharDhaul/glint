"""End to end on fixtures: ticker file + submissions.zip + facts_raw → companies.parquet."""

import zipfile
from datetime import date
from pathlib import Path

import orjson
import polars as pl
import pytest

from glint.contracts.db import COMPANIES
from glint.fixtures.sec import FIXTURE_DIR
from glint.ingest.sec.extract import extract_facts, load_whitelist
from glint.universe.build import CONTRACT_COLUMNS, build_companies, write_companies
from glint.universe.facts_profile import facts_profiles, revenue_tags

TICKERS = ["AAPL", "TSM", "AAC", "XOM", "JPM"]


@pytest.fixture(scope="module")
def folder(tmp_path_factory: pytest.TempPathFactory) -> Path:
    d = tmp_path_factory.mktemp("2026-10-29")
    manifest = orjson.loads((FIXTURE_DIR / "manifest.json").read_bytes())
    ciks = {f["ticker"]: f["cik"] for f in manifest["fixtures"]}
    with (
        zipfile.ZipFile(d / "submissions.zip", "w") as subs,
        zipfile.ZipFile(d / "companyfacts.zip", "w") as facts,
    ):
        for t in TICKERS:
            subs.writestr(
                f"CIK{ciks[t]}.json", (FIXTURE_DIR / f"{t}.submissions.json").read_bytes()
            )
            facts.writestr(
                f"CIK{ciks[t]}.json", (FIXTURE_DIR / f"{t}.companyfacts.json").read_bytes()
            )
    tick = orjson.loads((FIXTURE_DIR / "company_tickers_exchange.json").read_bytes())
    keep = {int(ciks[t]) for t in TICKERS}
    tick["data"] = [r for r in tick["data"] if int(r[0]) in keep]
    tick["data"].append([1999999999, "Ticker Only Co", "TOC", "OTC"])  # no submissions, no facts
    (d / "company_tickers_exchange.json").write_bytes(orjson.dumps(tick))
    extract_facts(
        d / "companyfacts.zip", d / "facts_raw", source_sha256="x", whitelist=load_whitelist()
    )
    return d


def test_facts_profile_taxonomy_and_currency(folder: Path) -> None:
    p = facts_profiles(folder / "facts_raw", revenue_tags())
    aapl, tsm = p["0000320193"], p["0001046179"]
    assert (aapl.taxonomy, aapl.reporting_currency, aapl.basis) == ("us-gaap", "USD", "revenue")
    assert (tsm.taxonomy, tsm.reporting_currency, tsm.basis) == ("ifrs-full", "TWD", "revenue")


def test_facts_profile_falls_back_to_all_facts_without_revenue(folder: Path) -> None:
    p = facts_profiles(folder / "facts_raw", [("us-gaap", "NoSuchRevenueTag")])
    assert (p["0000320193"].taxonomy, p["0000320193"].basis) == ("us-gaap", "all facts")
    assert p["0000320193"].reporting_currency == "USD"


def test_companies_table(folder: Path) -> None:
    df = build_companies(folder, date(2026, 10, 29))
    assert tuple(df.columns[: len(CONTRACT_COLUMNS)]) == CONTRACT_COLUMNS
    rows = {r["primary_ticker"]: r for r in df.iter_rows(named=True)}
    aapl = rows["AAPL"]
    assert aapl["sector"] == "Technology" and aapl["kind"] == "operating"
    assert aapl["exchange"] == "Nasdaq" and aapl["has_facts"] and aapl["last_annual_form"] == "10-K"
    tsm = rows["TSM"]
    assert tsm["is_foreign_filer"] and tsm["tickers"] == ["TSM", "TSMWF"]
    assert rows["AAC"]["kind"] == "spac"
    assert rows["JPM"]["sector"] == "Banks"
    assert rows["XOM"]["predecessor_cik"] == "0000034088"
    toc = rows["TOC"]
    assert not toc["has_facts"] and toc["exchange"] == "OTC"
    assert toc["classification_notes"] == ["no submissions member"]


def test_contract_columns_load_into_the_ddl(folder: Path) -> None:
    import duckdb  # noqa: PLC0415

    path = write_companies(folder, date(2026, 10, 29)).path
    con = duckdb.connect()
    con.execute(COMPANIES)
    cols = ", ".join(CONTRACT_COLUMNS)
    con.execute(f"INSERT INTO companies ({cols}) SELECT {cols} FROM read_parquet(?)", [str(path)])
    assert con.execute("SELECT count(*) FROM companies").fetchone() == (len(TICKERS) + 1,)
    assert pl.read_parquet(path).height == len(TICKERS) + 1
