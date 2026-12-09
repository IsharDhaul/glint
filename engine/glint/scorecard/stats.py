"""Pure statistics for the scorecard (WT-63). No I/O; every function states its definition.

Daily returns are a book's value over its value at the previous session, minus one; price
return only (D18). Annualised figures use `TRADING_DAYS_PER_YEAR` (252), the fund's own
convention (`glint.fund.risk`). Sharpe and Sortino take a risk-free rate of zero: Glint has no
sourced rate series, and a rate it didn't source would be a made-up number (principle 1).

`calibration_buckets` and `brier` are written once here; WT-67 reuses them.
"""

import itertools
import math
from collections.abc import Sequence
from dataclasses import dataclass

from glint.fund.risk import TRADING_DAYS_PER_YEAR

SESSIONS_PER_WEEK = 5
"""Weekly turnover: five sessions to a week. A convention, like 252 sessions to a year."""


def daily_returns(values: Sequence[float]) -> list[float]:
    """values[i] / values[i - 1] − 1 for each session after the first."""
    return [b / a - 1 for a, b in itertools.pairwise(values)]


def total_return(values: Sequence[float]) -> float | None:
    """Last value over first value, minus one; None with fewer than two values."""
    if len(values) < 2:
        return None
    return values[-1] / values[0] - 1


def max_drawdown(values: Sequence[float]) -> float | None:
    """The worst value ÷ the highest value so far − 1 (≤ 0); None with no values."""
    if not values:
        return None
    peak, worst = values[0], 0.0
    for v in values:
        peak = max(peak, v)
        worst = min(worst, v / peak - 1)
    return worst


def mean(xs: Sequence[float]) -> float:
    return sum(xs) / len(xs)


def sample_std(xs: Sequence[float]) -> float:
    """Sample standard deviation (n − 1); needs at least two values."""
    m = mean(xs)
    return math.sqrt(sum((x - m) ** 2 for x in xs) / (len(xs) - 1))


def volatility(returns: Sequence[float]) -> float:
    """Sample standard deviation of daily returns × √252."""
    return sample_std(returns) * math.sqrt(TRADING_DAYS_PER_YEAR)


def sharpe(returns: Sequence[float]) -> float | None:
    """Mean daily return ÷ its sample standard deviation × √252 (risk-free rate zero). None when
    the returns never varied: the ratio is not meaningful."""
    sd = sample_std(returns)
    if sd == 0:
        return None
    return mean(returns) / sd * math.sqrt(TRADING_DAYS_PER_YEAR)


def downside_deviation(returns: Sequence[float]) -> float:
    """√(mean of min(r, 0)²) over every daily return: target return zero."""
    return math.sqrt(sum(min(r, 0.0) ** 2 for r in returns) / len(returns))


def sortino(returns: Sequence[float]) -> float | None:
    """Mean daily return ÷ downside deviation × √252. None with no down day."""
    dd = downside_deviation(returns)
    if dd == 0:
        return None
    return mean(returns) / dd * math.sqrt(TRADING_DAYS_PER_YEAR)


def sharpe_standard_error(n_returns: int) -> float:
    """Approximate standard error of an annualised Sharpe ratio: 1 / √years, years = daily
    returns ÷ 252. (Exact for a Sharpe of zero; a larger Sharpe has a slightly larger one.)"""
    return 1 / math.sqrt(n_returns / TRADING_DAYS_PER_YEAR)


def weekly_turnover(traded: float, values: Sequence[float]) -> float | None:
    """Average weekly turnover: gross value traded ÷ the mean book value, per five sessions.
    None with less than one week of values: a weekly rate from two sessions is mostly noise."""
    if len(values) < SESSIONS_PER_WEEK:
        return None
    return traded / mean(values) / (len(values) / SESSIONS_PER_WEEK)


# --- calibration (WT-67 reuses these) -----------------------------------------------------------


@dataclass(frozen=True)
class Bucket:
    low: float
    high: float  # the last bucket includes it
    n: int
    hits: int

    @property
    def share(self) -> float | None:
        return None if self.n == 0 else self.hits / self.n


def calibration_buckets(
    pairs: Sequence[tuple[float, bool]], edges: Sequence[float]
) -> list[Bucket]:
    """(score, outcome) pairs into buckets [edges[i], edges[i + 1]); the last bucket includes
    its top edge. A score outside [edges[0], edges[-1]] is an error, never clipped."""
    out: list[Bucket] = []
    for i, (lo, hi) in enumerate(itertools.pairwise(edges)):
        last = i == len(edges) - 2
        inside = [hit for s, hit in pairs if lo <= s < hi or (last and s == hi)]
        out.append(Bucket(lo, hi, len(inside), sum(inside)))
    placed = sum(b.n for b in out)
    if placed != len(pairs):
        raise ValueError(f"{len(pairs) - placed} score(s) outside [{edges[0]}, {edges[-1]}]")
    return out


def brier(pairs: Sequence[tuple[float, bool]]) -> float | None:
    """Mean of (probability − outcome)², outcome 1 or 0; None with no pairs. Lower is better;
    always answering 0.5 scores 0.25."""
    if not pairs:
        return None
    return sum((p - (1.0 if hit else 0.0)) ** 2 for p, hit in pairs) / len(pairs)
