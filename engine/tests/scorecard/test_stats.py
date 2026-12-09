"""The scorecard's statistics on numbers small enough to check by hand."""

import math

import pytest

from glint.scorecard import stats


def test_returns_drawdown_and_total() -> None:
    values = [100.0, 110.0, 99.0, 108.9]
    assert stats.daily_returns(values) == pytest.approx([0.10, -0.10, 0.10])
    assert stats.total_return(values) == pytest.approx(0.089)
    assert stats.max_drawdown(values) == pytest.approx(99 / 110 - 1)
    assert stats.total_return([100.0]) is None and stats.max_drawdown([]) is None
    assert stats.max_drawdown([100.0]) == 0.0


def test_volatility_sharpe_and_sortino() -> None:
    r = [0.01, -0.01, 0.02, 0.0]  # mean 0.005
    sd = math.sqrt((0.005**2 + 0.015**2 + 0.015**2 + 0.005**2) / 3)
    assert stats.volatility(r) == pytest.approx(sd * math.sqrt(252))
    assert stats.sharpe(r) == pytest.approx(0.005 / sd * math.sqrt(252))
    downside = math.sqrt(0.01**2 / 4)  # one down day of four
    assert stats.sortino(r) == pytest.approx(0.005 / downside * math.sqrt(252))
    assert stats.sharpe([0.01, 0.01, 0.01]) is None  # never varied: not meaningful
    assert stats.sortino([0.01, 0.02]) is None  # no down day


def test_sharpe_standard_error_is_one_over_root_years() -> None:
    assert stats.sharpe_standard_error(252) == pytest.approx(1.0)
    assert stats.sharpe_standard_error(63) == pytest.approx(2.0)
    assert stats.sharpe_standard_error(1008) == pytest.approx(0.5)


def test_weekly_turnover() -> None:
    # 30,000 traded over ten sessions (two weeks) on a mean value of 100,000: 15% a week
    assert stats.weekly_turnover(30_000, [100_000.0] * 10) == pytest.approx(0.15)
    assert stats.weekly_turnover(0.0, []) is None
    assert stats.weekly_turnover(30_000, [100_000.0] * 4) is None  # under one week: no rate
    assert stats.weekly_turnover(30_000, [100_000.0] * 5) == pytest.approx(0.30)


def test_buckets_put_each_score_in_one_bucket() -> None:
    pairs = [(0.0, True), (0.25, False), (0.49, True), (0.5, True), (1.0, False)]
    low, high = stats.calibration_buckets(pairs, [0, 0.5, 1])
    assert (low.n, low.hits, low.share) == (3, 2, pytest.approx(2 / 3))
    assert (high.n, high.hits, high.share) == (2, 1, 0.5)  # 1.0 is in the last bucket
    empty = stats.calibration_buckets([], [0, 0.5, 1])
    assert [b.share for b in empty] == [None, None]
    with pytest.raises(ValueError, match="outside"):
        stats.calibration_buckets([(1.2, True)], [0, 0.5, 1])


def test_brier_on_a_planted_set() -> None:
    planted = [(0.9, True), (0.8, True), (0.3, False), (0.6, False)]
    # (0.1² + 0.2² + 0.3² + 0.6²) / 4 = 0.5 / 4
    assert stats.brier(planted) == pytest.approx(0.125)
    assert stats.brier([(0.5, hit) for _, hit in planted]) == pytest.approx(0.25)
    assert stats.brier([(1.0, True), (0.0, False)]) == 0.0
    assert stats.brier([]) is None
