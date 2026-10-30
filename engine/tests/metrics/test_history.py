"""metric_history: per-period series for the drawer sparklines (FY last 10, TTM last 12)."""

from datetime import date

import polars as pl
import pytest

from glint.metrics.history import HISTORY_METRICS, build_history
from glint.metrics.params import Params
from tests.metrics.helpers import companies, fin

D = date
E0, E1 = D(2026, 6, 30), D(2025, 6, 30)


@pytest.fixture(scope="module")
def hist() -> pl.DataFrame:
    rows: list[tuple[object, ...]] = []
    for basis, end, scale in (("ttm", E0, 1.0), ("ttm", E1, 0.8), ("fy", D(2025, 12, 31), 0.9)):
        rows += [
            ("A", "revenue", basis, end, 1000 * scale),
            ("A", "gross_profit", basis, end, 400 * scale),
            ("A", "operating_income", basis, end, 100 * scale),
            ("A", "fcf", basis, end, 50 * scale, True),
            ("A", "pretax_income", basis, end, 80 * scale),
            ("A", "income_tax", basis, end, 16 * scale),
            ("A", "ebitda", basis, end, 120 * scale, True),
        ]
    rows += [
        ("A", "diluted_shares", "q", E0, 105),
        ("A", "diluted_shares", "q", E1, 100),
        ("A", "total_debt", "mrq", E0, 300, True),
        ("A", "equity", "mrq", E0, 500),
        ("A", "cash", "mrq", E0, 100),
        ("A", "total_debt", "mrq", E1, 300, True),
        ("A", "equity", "mrq", E1, 400),
        ("A", "cash", "mrq", E1, 100),
        ("K", "revenue", "ttm", E0, 10),
        ("K", "gross_profit", "ttm", E0, 5),
    ]
    cos = companies([{"cik": "A"}, {"cik": "K", "sector": "Banks"}])
    return build_history(cos, fin(rows), Params(), window=45)


def point(h: pl.DataFrame, cik: str, mid: str, basis: str, end: date) -> float | None:
    hit = h.filter(
        (pl.col("cik") == cik) & (pl.col("metric_id") == mid) & (pl.col("basis") == basis)
        & (pl.col("period_end") == end)
    )  # fmt: skip
    return hit["value"][0] if hit.height else None


def test_series(hist: pl.DataFrame) -> None:
    assert set(hist["metric_id"].unique()) <= set(HISTORY_METRICS)
    assert point(hist, "A", "revenue_ttm", "ttm", E0) == 1000
    assert point(hist, "A", "revenue_ttm", "ttm", E1) == 800
    assert point(hist, "A", "revenue_ttm", "fy", D(2025, 12, 31)) == 900
    assert point(hist, "A", "operating_margin", "ttm", E1) == pytest.approx(0.1)
    assert point(hist, "A", "gross_margin", "fy", D(2025, 12, 31)) == pytest.approx(0.4)
    assert point(hist, "A", "fcf_margin", "ttm", E0) == pytest.approx(0.05)
    assert point(hist, "A", "share_count_change_yoy", "ttm", E0) == pytest.approx(0.05)


def test_growth_and_leverage_points(hist: pl.DataFrame) -> None:
    assert point(hist, "A", "revenue_growth_yoy", "ttm", E0) == pytest.approx(0.25)  # 1,000/800
    # net debt 300 − 100 = 200 over EBITDA 100 + D&A 20 = 120 (TTM to E0)
    assert point(hist, "A", "net_debt_to_ebitda", "ttm", E0) == pytest.approx(200 / 120)


def test_roic_point(hist: pl.DataFrame) -> None:
    # NOPAT 100 × (1 − 16/80) = 80; IC (300 + 500 − 100) = 700 and (300 + 400 − 100) = 600
    assert point(hist, "A", "roic", "ttm", E0) == pytest.approx(80 / 650)
    assert point(hist, "A", "roic", "ttm", E1) is None  # no balance sheet a year before


def test_applicability_and_no_null_rows(hist: pl.DataFrame) -> None:
    assert point(hist, "K", "gross_margin", "ttm", E0) is None  # n/m for banks: no series
    assert point(hist, "K", "revenue_ttm", "ttm", E0) == 10
    assert hist["value"].null_count() == 0
