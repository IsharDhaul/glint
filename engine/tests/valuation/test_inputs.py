"""Valuation inputs from the build (WT-25 step 1): values, periods, sources and reasons."""

from datetime import date, timedelta

import duckdb
import pytest

from glint.contracts.enums import NoteCode
from glint.financials.concepts import load_concepts
from glint.valuation.inputs import read_inputs
from tests.valuation.conftest import fin_row, priced_company

ACCN_K = "0000000001-26-000010"
ACCN_Q = "0000000001-26-000020"


def _filed_company(con: duckdb.DuckDBPyConnection) -> tuple[str, str, date, date]:
    cik, ticker, mrq, px = priced_company(con)
    fin_row(con, cik, "fcf", "ttm", mrq, value=5.0e8, accn=ACCN_Q, derived=True)
    fin_row(con, cik, "revenue", "ttm", mrq, value=4.0e9, accn=ACCN_Q, tag="Revenues")
    fin_row(con, cik, "diluted_shares", "q", mrq, value=1.0e8, start=mrq - timedelta(days=90),
            tag="WeightedAverageNumberOfDilutedSharesOutstanding", accn=ACCN_Q,
            filed=mrq + timedelta(days=30), unit="shares")  # fmt: skip
    fin_row(con, cik, "total_debt", "mrq", mrq, value=9.0e8, accn=ACCN_Q, derived=True)
    return cik, ticker, mrq, px


def test_every_input_has_a_value_period_and_source(build: duckdb.DuckDBPyConnection) -> None:
    cik, ticker, mrq, px = _filed_company(build)
    i = read_inputs(build.cursor(), cik)
    snap = build.execute(
        "SELECT net_debt, price FROM metrics_snapshot WHERE cik = ?", [cik]
    ).fetchone()
    assert snap is not None
    assert (i.fcf_ttm, i.net_debt, i.diluted_shares, i.price) == (5.0e8, snap[0], 1.0e8, snap[1])
    assert i.blocker is None and i.company.ticker == ticker
    by = {x.name: x for x in i.listed}
    assert list(by) == ["fcf_ttm", "net_debt", "diluted_shares", "price"]
    assert (by["fcf_ttm"].period_end, by["fcf_ttm"].accession) == (mrq, ACCN_Q)
    assert by["fcf_ttm"].note is not None and by["fcf_ttm"].note.code is NoteCode.DERIVED_INPUT
    assert (by["net_debt"].period_end, by["net_debt"].accession) == (mrq, ACCN_Q)
    assert (by["diluted_shares"].period_end, by["diluted_shares"].accession) == (mrq, ACCN_Q)
    assert (by["price"].period_end, by["price"].accession) == (px, None)
    assert "tier 2" in by["price"].source
    assert all(x.source for x in i.listed)


def test_fcf_is_read_at_the_company_ttm_end_never_an_older_one(
    build: duckdb.DuckDBPyConnection,
) -> None:
    cik, _, mrq, _ = _filed_company(build)
    later = mrq + timedelta(days=91)
    fin_row(build, cik, "revenue", "ttm", later, value=4.2e9, accn=ACCN_Q, tag="Revenues")
    i = read_inputs(build.cursor(), cik)
    assert i.fcf_ttm is None
    assert i.blocker is not None and i.blocker.code is NoteCode.MISSING_INPUT
    assert str(later) in i.blocker.message


def test_shares_prefer_the_latest_period_and_the_three_month_count(
    build: duckdb.DuckDBPyConnection,
) -> None:
    cik, _, mrq, _ = _filed_company(build)
    # The fiscal year ending at the same date (a 10-K) loses to the 3-month count ...
    fin_row(build, cik, "diluted_shares", "fy", mrq, value=1.1e8, accn=ACCN_K, unit="shares")
    assert read_inputs(build.cursor(), cik).diluted_shares == 1.0e8
    # ... but a later fiscal year (Q4 is never filed) wins over an older quarter.
    later = mrq + timedelta(days=91)
    fin_row(build, cik, "diluted_shares", "fy", later, value=1.2e8, accn=ACCN_K, unit="shares")
    i = read_inputs(build.cursor(), cik)
    assert i.diluted_shares == 1.2e8
    assert next(x for x in i.listed if x.name == "diluted_shares").accession == ACCN_K


def test_a_split_after_the_filing_adjusts_shares_one_before_it_does_not(
    build: duckdb.DuckDBPyConnection,
) -> None:
    cik, ticker, mrq, px = _filed_company(build)
    end, filed = px - timedelta(days=60), px - timedelta(days=20)  # period, then issued
    assert mrq - end < timedelta(days=366)
    build.execute(
        "UPDATE financials SET period_end = ?, filed = ? WHERE cik = ? AND line_item = 'diluted_shares'",
        [end, filed, cik],
    )
    build.execute("DELETE FROM price_splits WHERE ticker = ?", [ticker])
    build.execute(
        "INSERT INTO price_splits VALUES (?, ?, 1, 2)", [ticker, filed - timedelta(days=5)]
    )
    assert read_inputs(build.cursor(), cik).diluted_shares == 1.0e8  # already in the filing
    build.execute(
        "INSERT INTO price_splits VALUES (?, ?, 1, 4)", [ticker, filed + timedelta(days=1)]
    )
    build.execute("INSERT INTO price_splits VALUES (?, ?, 1, 3)", [ticker, px + timedelta(days=1)])
    i = read_inputs(build.cursor(), cik)
    assert i.diluted_shares == 4.0e8, "the split after the filing, not one after the price date"
    note = i.notes["diluted_shares"]
    assert note.code is NoteCode.DERIVED_INPUT and "4-for-1" in note.message


@pytest.mark.parametrize(("age", "stale"), [(365, False), (366, True)])
def test_share_count_staleness_matches_the_market_cap_rule(
    build: duckdb.DuckDBPyConnection, age: int, stale: bool
) -> None:
    """The same limit as market cap (config/concepts.yaml shares_stale_days = 365)."""
    assert load_concepts().params.shares_stale_days == 365
    cik, _, mrq, _ = priced_company(build)
    fin_row(build, cik, "fcf", "ttm", mrq, value=5.0e8)
    fin_row(build, cik, "cash", "mrq", mrq, value=1.0e8)
    fin_row(
        build, cik, "diluted_shares", "q", mrq - timedelta(days=age), value=1.0e8, unit="shares"
    )
    i = read_inputs(build.cursor(), cik)
    if stale:
        assert i.diluted_shares is None
        assert i.blocker is not None and i.blocker.code is NoteCode.STALE_DATA
    else:
        assert i.diluted_shares == 1.0e8 and i.blocker is None


def test_net_debt_is_dated_at_the_balance_sheet_not_a_later_ttm_end(
    build: duckdb.DuckDBPyConnection,
) -> None:
    cik, _, mrq, _ = _filed_company(build)
    later = mrq + timedelta(days=91)  # a TTM end after the last balance sheet
    fin_row(build, cik, "fcf", "ttm", later, value=6.0e8, accn=ACCN_K)
    nd = next(x for x in read_inputs(build.cursor(), cik).listed if x.name == "net_debt")
    assert (nd.period_end, nd.accession) == (mrq, ACCN_Q)


def test_net_debt_keeps_the_build_note(build: duckdb.DuckDBPyConnection) -> None:
    cik, *_ = _filed_company(build)
    msg = "total_debt leaves out a finance lease (the filing doesn't say where it's presented)"
    build.execute("DELETE FROM metric_notes WHERE cik = ? AND metric_id = 'net_debt'", [cik])
    build.execute(
        "INSERT INTO metric_notes VALUES (?, 'net_debt', 'INPUT_EXCLUDES', ?)", [cik, msg]
    )
    i = read_inputs(build.cursor(), cik)
    assert (
        i.notes["net_debt"].code is NoteCode.INPUT_EXCLUDES and i.notes["net_debt"].message == msg
    )
    assert i.blocker is None, "a note on a present value never blocks"


def test_sector_and_price_basis_block_like_enterprise_value(
    build: duckdb.DuckDBPyConnection,
) -> None:
    row = build.execute(
        "SELECT cik, code FROM metric_notes WHERE metric_id = 'enterprise_value'"
        " AND code IN ('NOT_APPLICABLE_SECTOR', 'FOREIGN_PRICE_BASIS') ORDER BY cik LIMIT 1"
    ).fetchone()
    assert row is not None
    i = read_inputs(build.cursor(), row[0])
    assert i.blocker is not None and i.blocker.code == NoteCode(row[1])


def test_missing_inputs_are_null_with_reasons_never_filled(
    build: duckdb.DuckDBPyConnection,
) -> None:
    cik, *_ = priced_company(build)  # no filing rows at all
    i = read_inputs(build.cursor(), cik)
    assert i.fcf_ttm is None and i.diluted_shares is None
    assert i.notes["fcf_ttm"].code is NoteCode.MISSING_INPUT
    assert i.notes["diluted_shares"].code is NoteCode.MISSING_INPUT
    assert i.blocker == i.notes["fcf_ttm"]
