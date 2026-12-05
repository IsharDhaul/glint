"""Valuation fixtures: a small synthetic build with hand-made filing rows. Never real data.

The synthetic build has no `financials` rows, so `fin_row` adds the few a test needs, exactly as
the pipeline would store them.
"""

from collections.abc import Iterator
from datetime import date
from pathlib import Path

import duckdb
import pytest

from glint.contracts.metrics import load_registry
from glint.fixtures.synthetic import generate, write_build

N = 120
SEED = 7


@pytest.fixture(scope="session")
def synthetic_db(tmp_path_factory: pytest.TempPathFactory) -> Path:
    registry = load_registry(treat_all_as_live=True)
    path = tmp_path_factory.mktemp("valuation") / "base.duckdb"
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
    start: date | None = None,
    tag: str | None = None,
    accn: str = "0000000000-26-000001",
    filed: date | None = None,
    derived: bool = False,
    unit: str = "USD",
) -> None:
    con.execute(
        "INSERT INTO financials (cik, line_item, basis, period_end, period_start, value, unit,"
        " source_tag, source_accn, filed, first_filed_value, first_filed_date, derived)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [cik, item, basis, end, start, value, unit, tag, accn, filed, value, filed, derived],
    )


def priced_company(con: duckdb.DuckDBPyConnection) -> tuple[str, str, date, date]:
    """(cik, ticker, MRQ date, price date) of a company with a price, net debt and market cap
    whose enterprise value isn't ruled out by sector or price basis."""
    row = con.execute(
        "SELECT s.cik, s.ticker, s.as_of_fundamentals, s.as_of_prices FROM metrics_snapshot s"
        " WHERE s.price IS NOT NULL AND s.net_debt IS NOT NULL AND s.market_cap IS NOT NULL"
        " AND s.enterprise_value IS NOT NULL AND s.as_of_fundamentals IS NOT NULL"
        " ORDER BY s.cik LIMIT 1"
    ).fetchone()
    assert row is not None
    return row[0], row[1], row[2], row[3]
