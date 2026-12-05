"""Research fixtures: a small synthetic build with hand-made filing rows. Never real data.

The synthetic build has no `financials` rows, so `plant_financials` adds a company's few rows the
way the pipeline stores them. Everything is fictional: "Synthetic Co" names, SYN tickers.
"""

from collections.abc import Iterator
from datetime import date
from pathlib import Path

import duckdb
import pytest

from glint.contracts.config import load_valuation
from glint.contracts.metrics import load_registry
from glint.fixtures.synthetic import generate, write_build
from glint.research.digest import Digest, DigestInputs, build_digest
from glint.research.read import read_digest_inputs

N = 120
SEED = 7
ACCN_10K = "0009000001-25-000010"
ACCN_10Q = "0009000001-25-000031"
TTM_END = date(2025, 9, 30)
FY_END = date(2024, 12, 31)


@pytest.fixture(scope="session")
def synthetic_db(tmp_path_factory: pytest.TempPathFactory) -> Path:
    registry = load_registry(treat_all_as_live=True)
    path = tmp_path_factory.mktemp("research") / "base.duckdb"
    write_build(generate(N, SEED, registry), registry, path)
    return path


@pytest.fixture
def build(synthetic_db: Path, tmp_path: Path) -> Iterator[duckdb.DuckDBPyConnection]:
    """A writable copy of the synthetic build, so a test can add rows."""
    copy = tmp_path / "build.duckdb"
    copy.write_bytes(synthetic_db.read_bytes())
    con = duckdb.connect(str(copy))
    yield con
    con.close()


def fin_row(
    con: duckdb.DuckDBPyConnection,
    cik: str,
    item: str,
    basis: str,
    end: date,
    *,
    value: float,
    accn: str = ACCN_10Q,
    filed: date = date(2025, 10, 30),
    tag: str | None = None,
    start: date | None = None,
    derived: bool = False,
) -> None:
    con.execute(
        "INSERT INTO financials (cik, line_item, basis, period_end, period_start, value, unit,"
        " source_tag, source_accn, filed, first_filed_value, first_filed_date, derived)"
        " VALUES (?, ?, ?, ?, ?, ?, 'USD', ?, ?, ?, ?, ?, ?)",
        [cik, item, basis, end, start, value, tag, accn, filed, value, filed, derived],
    )


def plant_financials(con: duckdb.DuckDBPyConnection, cik: str) -> None:
    """A quarter's TTM flows and balances, plus last year's annual report."""
    ttm = {
        "revenue": 1_240_000_000.0,
        "operating_income": 210_000_000.0,
        "net_income": 150_000_000.0,
        "cfo": 260_000_000.0,
        "capex": 40_000_000.0,
        "fcf": 220_000_000.0,
    }
    for item, v in ttm.items():
        fin_row(con, cik, item, "ttm", TTM_END, value=v, derived=item == "fcf")
    mrq = {
        "cash": 300_000_000.0,
        "total_debt": 500_000_000.0,
        "equity": 900_000_000.0,
        "total_assets": 2_100_000_000.0,
    }
    for item, v in mrq.items():
        fin_row(con, cik, item, "mrq", TTM_END, value=v, tag="Tag" + item.title().replace("_", ""))
    fin_row(
        con,
        cik,
        "revenue",
        "fy",
        FY_END,
        value=1_100_000_000.0,
        accn=ACCN_10K,
        filed=date(2025, 2, 20),
        tag="Revenues",
    )


def company_cik(con: duckdb.DuckDBPyConnection, *, domestic: bool = True) -> str:
    row = con.execute(
        "SELECT c.cik FROM companies c JOIN metrics_snapshot s USING (cik)"
        " WHERE c.is_foreign_filer = ? AND s.market_cap IS NOT NULL ORDER BY c.cik LIMIT 1",
        [not domestic],
    ).fetchone()
    assert row is not None
    return row[0]


def inputs_for(con: duckdb.DuckDBPyConnection, cik: str) -> DigestInputs:
    return read_digest_inputs(
        con,
        cik,
        registry=load_registry(treat_all_as_live=True),
        build_id="synthetic",
        valuation=load_valuation(),
        filing=None,
        filing_null_reason="not fetched in tests",
    )


def digest_for(con: duckdb.DuckDBPyConnection, cik: str) -> Digest:
    return build_digest(inputs_for(con, cik))
