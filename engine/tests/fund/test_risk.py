"""Risk figures (WT-26 step 5)."""

import itertools
import math
import statistics
from datetime import date, timedelta

import pytest

from glint.contracts.enums import NoteCode, Sector
from glint.contracts.fund import NavPoint, Position
from glint.fund import risk


def points(navs: list[float], spys: list[float | None]) -> list[NavPoint]:
    peak = 0.0
    out: list[NavPoint] = []
    for i, (n, s) in enumerate(zip(navs, spys, strict=True)):
        peak = max(peak, n)
        out.append(
            NavPoint(
                session=date(2026, 1, 1) + timedelta(days=i),
                nav=n,
                cash=0.0,
                positions_value=n,
                spy_close=s,
                drawdown=n / peak - 1,
            )
        )
    return out


def pos(t: str, value: float, sector: Sector | None) -> Position:
    return Position(
        ticker=t,
        cik="1",
        sector=sector,
        quantity=1,
        cost_basis=1,
        close=value,
        close_date=date(2026, 1, 1),
        value=value,
        weight=None,
        frozen=False,
    )


def test_exposures_by_name_and_sector_and_cash() -> None:
    r = risk.report(
        points([1000.0], [1.0]),
        [pos("A", 300, Sector.TECHNOLOGY), pos("B", 200, Sector.TECHNOLOGY), pos("C", 100, None)],
        cash=400.0,
    )
    assert r.by_name == {"A": 0.3, "B": 0.2, "C": 0.1}
    assert r.by_sector == {"Technology": 0.5, "unknown": 0.1}
    assert r.cash_weight == 0.4


def test_volatility_and_beta_are_null_below_20_returns() -> None:
    r = risk.report(points([100.0 + i for i in range(20)], [1.0 + i for i in range(20)]), [], 0.0)
    assert r.returns_used == 19
    assert r.volatility is None and r.beta is None
    assert r.notes["volatility"].code is NoteCode.INSUFFICIENT_HISTORY
    assert r.notes["beta"].code is NoteCode.INSUFFICIENT_HISTORY


def test_volatility_and_beta_match_textbook_formulas() -> None:
    spy = [100.0]
    navs = [1000.0]
    for i in range(30):
        m = 0.01 * math.sin(i)
        spy.append(spy[-1] * (1 + m))
        navs.append(navs[-1] * (1 + 1.5 * m + 0.002 * math.cos(3 * i)))
    r = risk.report(points(navs, list[float | None](spy)), [], 0.0)
    fr = [b / a - 1 for a, b in itertools.pairwise(navs)]
    sr = [b / a - 1 for a, b in itertools.pairwise(spy)]
    assert r.volatility == pytest.approx(statistics.stdev(fr) * math.sqrt(252))
    assert r.beta == pytest.approx(statistics.covariance(fr, sr) / statistics.variance(sr))
    assert r.max_drawdown == min(p.drawdown for p in points(navs, list[float | None](spy)))


def test_beta_skips_sessions_without_spy() -> None:
    navs = [100.0 * (1 + 0.01 * i) for i in range(22)]
    spys: list[float | None] = [50.0 * (1 + 0.02 * i) for i in range(22)]
    spys[10] = None  # 21 returns, two lose their pair: 19 left
    r = risk.report(points(navs, spys), [], 0.0)
    assert r.volatility is not None and r.beta is None
    assert "19 daily returns" in r.notes["beta"].message


def test_no_nav_yet() -> None:
    r = risk.report([], [], None)
    assert r.session is None and r.notes["volatility"].code is NoteCode.INSUFFICIENT_HISTORY
