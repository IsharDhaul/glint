"""Risk figures (WT-26 step 5), computed from the fund's own NAV snapshots and positions.

| Figure | Definition |
|---|---|
| Exposure by name | position value ÷ NAV, at the latest session |
| Exposure by sector | Σ position values in a Glint sector ÷ NAV ("unknown" if the build has none) |
| Cash | cash ÷ NAV |
| Drawdown | NAV ÷ highest NAV so far − 1, now and at its worst |
| Volatility | sample standard deviation of daily NAV returns × √252 |
| Beta | sample covariance of daily fund and SPY returns ÷ sample variance of SPY's |

Daily returns are NAV over the previous session's NAV, minus one; price return only (D18).
Volatility and beta need at least `MIN_RETURNS` daily returns; below that they are null with
INSUFFICIENT_HISTORY, never a number from too little data.
"""

import itertools
import math
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date

from glint.contracts.api import CellNote
from glint.contracts.enums import NoteCode
from glint.contracts.fund import NavPoint, Position

MIN_RETURNS = 20
"""Daily returns needed for volatility and beta: the brief's "n/a below 20 sessions". A
definition of the statistic (like WT-22's 63-session ADV), not a trading threshold."""

TRADING_DAYS_PER_YEAR = 252
"""Annualisation: √252 for daily volatility. A convention, stated."""

UNKNOWN_SECTOR = "unknown"


@dataclass(frozen=True)
class RiskReport:
    session: date | None
    nav: float | None
    cash_weight: float | None
    by_name: dict[str, float] = field(default_factory=dict[str, float])
    by_sector: dict[str, float] = field(default_factory=dict[str, float])
    drawdown: float | None = None
    max_drawdown: float | None = None
    volatility: float | None = None
    beta: float | None = None
    returns_used: int = 0
    notes: dict[str, CellNote] = field(default_factory=dict[str, CellNote])


def _mean(xs: Sequence[float]) -> float:
    return sum(xs) / len(xs)


def _sample_cov(xs: Sequence[float], ys: Sequence[float]) -> float:
    mx, my = _mean(xs), _mean(ys)
    return sum((x - mx) * (y - my) for x, y in zip(xs, ys, strict=True)) / (len(xs) - 1)


def report(
    points: Sequence[NavPoint], positions: Sequence[Position], cash: float | None
) -> RiskReport:
    notes: dict[str, CellNote] = {}
    if not points:
        msg = "The fund has no NAV yet"
        return RiskReport(
            None,
            None,
            None,
            notes={
                k: CellNote(code=NoteCode.INSUFFICIENT_HISTORY, message=msg)
                for k in ("cash_weight", "drawdown", "max_drawdown", "volatility", "beta")
            },
        )
    pts = sorted(points, key=lambda p: p.session)
    last = pts[-1]
    nav = last.nav
    by_name: dict[str, float] = {}
    by_sector: dict[str, float] = {}
    for p in positions:
        if p.value is None:
            notes[f"by_name.{p.ticker}"] = CellNote(
                code=NoteCode.MISSING_INPUT, message=f"{p.ticker} has no close to value it at"
            )
            continue
        w = p.value / nav
        by_name[p.ticker] = w
        key = p.sector.value if p.sector else UNKNOWN_SECTOR
        by_sector[key] = by_sector.get(key, 0.0) + w

    rets: list[float] = []
    spy: list[float | None] = []
    for a, b in itertools.pairwise(pts):
        rets.append(b.nav / a.nav - 1)
        if a.spy_close and b.spy_close:
            spy.append(b.spy_close / a.spy_close - 1)
        else:
            spy.append(None)

    vol: float | None = None
    if len(rets) >= MIN_RETURNS:
        vol = math.sqrt(_sample_cov(rets, rets)) * math.sqrt(TRADING_DAYS_PER_YEAR)
    else:
        notes["volatility"] = CellNote(
            code=NoteCode.INSUFFICIENT_HISTORY,
            message=f"{len(rets)} daily returns; volatility needs at least {MIN_RETURNS}",
        )

    beta: float | None = None
    pairs = [(r, s) for r, s in zip(rets, spy, strict=True) if s is not None]
    if len(pairs) < MIN_RETURNS:
        notes["beta"] = CellNote(
            code=NoteCode.INSUFFICIENT_HISTORY,
            message=f"{len(pairs)} daily returns with SPY alongside;"
            f" beta needs at least {MIN_RETURNS}",
        )
    else:
        fr, sr = [p[0] for p in pairs], [p[1] for p in pairs]
        var = _sample_cov(sr, sr)
        if var > 0:
            beta = _sample_cov(fr, sr) / var
        else:
            notes["beta"] = CellNote(
                code=NoteCode.NEGATIVE_DENOMINATOR,
                message="SPY did not move: beta is not meaningful",
            )

    return RiskReport(
        session=last.session,
        nav=nav,
        cash_weight=None if cash is None else cash / nav,
        by_name=by_name,
        by_sector=dict(sorted(by_sector.items(), key=lambda kv: -kv[1])),
        drawdown=last.drawdown,
        max_drawdown=min(p.drawdown for p in pts),
        volatility=vol,
        beta=beta,
        returns_used=len(rets),
        notes=notes,
    )
