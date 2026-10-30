"""Balance sheet and health: liquidity and interest coverage."""

from datetime import date

import polars as pl
import pytest

from tests.metrics.frames import cell, run

D = date
NOW = D(2026, 6, 30)


def rows_of(cik: str, basis: str, **items: float) -> list[tuple[object, ...]]:
    return [(cik, k, basis, NOW, v) for k, v in items.items()]


@pytest.fixture(scope="module")
def out() -> pl.DataFrame:
    rows = [
        *rows_of("B", "ttm", operating_income=150, interest_expense=30),
        *rows_of("B", "mrq", current_assets=500, current_liabilities=400),
        *rows_of("N", "ttm", operating_income=-20, revenue=10),  # no interest expense tag
        *rows_of("N", "mrq", current_assets=50, current_liabilities=0),
        *rows_of("Z", "ttm", operating_income=10, interest_expense=0),
    ]
    return run(rows, [{"cik": "B"}, {"cik": "N"}, {"cik": "Z"}])


def test_values(out: pl.DataFrame) -> None:
    assert cell(out, "B", "current_ratio") == (1.25, None, None)
    assert cell(out, "B", "interest_coverage") == (5.0, None, None)


def test_negative_ebit_keeps_coverage_but_no_interest_is_nm(out: pl.DataFrame) -> None:
    v, c, m = cell(out, "N", "interest_coverage")
    assert (v, c) == (None, "NO_INTEREST_EXPENSE")
    assert m == "interest_coverage: no interest expense reported for the TTM to 2026-06-30"
    assert cell(out, "Z", "interest_coverage")[1] == "NO_INTEREST_EXPENSE"  # reported as zero


def test_zero_current_liabilities(out: pl.DataFrame) -> None:
    assert cell(out, "N", "current_ratio") == (
        None, "NEGATIVE_DENOMINATOR", "current_liabilities_mrq ≤ 0",
    )  # fmt: skip
