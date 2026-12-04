import duckdb

from glint.contracts.db import BUILD_TABLES, PRICES_DAILY_COLUMNS, metrics_snapshot_ddl
from tests.contracts.test_screen import REGISTRY


def test_all_ddl_executes() -> None:
    con = duckdb.connect()
    for ddl in [*BUILD_TABLES.values(), metrics_snapshot_ddl(REGISTRY)]:
        con.execute(ddl)
    cols = {r[0]: r[1] for r in con.execute("DESCRIBE metrics_snapshot").fetchall()}
    assert cols["roic"] == "DOUBLE"
    assert cols["dps_no_cut_5y"] == "BOOLEAN"
    assert cols["cik"] == "VARCHAR"


def test_up_c_columns_default_for_producers_that_omit_them() -> None:
    """Synthetic builds and older producers insert companies without the Up-C columns."""
    con = duckdb.connect()
    con.execute(BUILD_TABLES["companies"])
    con.execute(
        "INSERT INTO companies (cik, name, tickers, sector, kind, is_foreign_filer, is_reit,"
        " has_facts, nt_filing_12m, fy_end_changed)"
        " VALUES ('1', 'X', ['X'], 'Technology', 'operating', false, false, true, false, false)"
    )
    assert con.execute("SELECT is_up_c, up_c_evidence FROM companies").fetchone() == (False, None)


def test_finance_lease_columns_are_null_for_producers_that_omit_them() -> None:
    con = duckdb.connect()
    con.execute(BUILD_TABLES["companies"])
    con.execute(
        "INSERT INTO companies (cik, name, tickers, sector, kind, is_foreign_filer, is_reit,"
        " has_facts, nt_filing_12m, fy_end_changed)"
        " VALUES ('1', 'X', ['X'], 'Technology', 'operating', false, false, true, false, false)"
    )
    row = con.execute("SELECT finance_lease_status, finance_lease_evidence FROM companies")
    assert row.fetchone() == (None, None)


def test_display_name_is_null_for_producers_that_omit_it() -> None:
    """A producer that leaves display_name out gets null; readers fall back to name (WT-19)."""
    con = duckdb.connect()
    con.execute(BUILD_TABLES["companies"])
    con.execute(
        "INSERT INTO companies (cik, name, tickers, sector, kind, is_foreign_filer, is_reit,"
        " has_facts, nt_filing_12m, fy_end_changed)"
        " VALUES ('1', 'X', ['X'], 'Technology', 'operating', false, false, true, false, false)"
    )
    assert con.execute("SELECT display_name FROM companies").fetchone() == (None,)


def test_price_tables_match_the_raw_store_columns() -> None:
    """prices_daily carries the raw bar columns; price_splits the raw split columns WT-20 copies."""
    con = duckdb.connect()
    con.execute(BUILD_TABLES["prices_daily"])
    con.execute(BUILD_TABLES["price_splits"])
    bars = {r[0]: r[1] for r in con.execute("DESCRIBE prices_daily").fetchall()}
    assert bars == PRICES_DAILY_COLUMNS
    splits = [r[0] for r in con.execute("DESCRIBE price_splits").fetchall()]
    assert splits == ["ticker", "execution_date", "split_from", "split_to"]
