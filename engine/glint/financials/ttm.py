"""Trailing twelve months for flows (§4.3 rule 6). Pure.

TTM at a quarter end is the sum of the 4 discrete quarters ending there, which must be contiguous
and must not straddle a fiscal-year change (rule 14). At a fiscal year end, TTM is the FY value,
and the sum of the 4 quarters is checked against it.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field, replace
from datetime import date

from glint.financials.concepts import DurationBounds, DurationClass
from glint.financials.periods import Period, classify, is_contiguous
from glint.financials.select import Value


@dataclass
class TtmResult:
    values: dict[date, Value] = field(default_factory=dict[date, Value])
    warnings: list[str] = field(default_factory=list[str])


def four_quarters(
    end: date, quarters: Mapping[date, Value], gap_days: int = 1
) -> tuple[Value, ...] | None:
    """The 4 contiguous discrete quarters ending at `end`, oldest first, or None."""
    by_end = dict(quarters)
    q = by_end.get(end)
    if q is None:
        return None
    chain = [q]
    while len(chain) < 4:
        prev = next(
            (p for p in by_end.values() if is_contiguous(p.period, chain[0].period, gap_days)),
            None,
        )
        if prev is None:
            return None
        chain.insert(0, prev)
    return tuple(chain)


def _straddles(start: date, end: date, breaks: Iterable[date]) -> bool:
    """A break `b` is the last day of a fiscal year before a change; windows must not span it."""
    return any(start <= b < end for b in breaks)


def _summed(quarters: tuple[Value, ...]) -> Value:
    latest = max(quarters, key=lambda v: (v.filed, v.source_accn or ""))
    firsts = [q.first_filed_value for q in quarters]
    has_first = all(f is not None for f in firsts)
    start = quarters[0].period.start
    end = quarters[-1].period.end
    return Value(
        item=latest.item,
        period=Period(end=end, start=start),
        value=sum(q.value for q in quarters),
        unit=latest.unit,
        source_tag=None,
        source_accn=latest.source_accn,
        filed=latest.filed,
        first_filed_value=sum(f for f in firsts if f is not None) if has_first else None,
        first_filed_date=(
            max(q.first_filed_date or q.filed for q in quarters) if has_first else None
        ),
        derived=any(q.derived for q in quarters),
        inputs=tuple(f"Σ {q.period.label()}" for q in quarters),
    )


def ttm_series(
    fiscal_years: Mapping[date, Value],
    quarters: Mapping[date, Value],
    bounds: DurationBounds,
    *,
    additive: bool = True,
    gap_days: int = 1,
    tolerance: float = 0.005,
    breaks: Iterable[date] = (),
) -> TtmResult:
    """TTM values keyed by period end, oldest first, plus FY consistency warnings."""
    breaks = tuple(breaks)
    out = TtmResult()
    for end in sorted(set(quarters) | set(fiscal_years)):
        four = four_quarters(end, quarters, gap_days) if additive else None
        if four is not None:
            start = four[0].period.start
            assert start is not None
            span = Period(end=end, start=start)
            if _straddles(start, end, breaks) or (
                classify(span, bounds) is not DurationClass.FISCAL_YEAR
            ):
                four = None
        fy = fiscal_years.get(end)
        if fy is not None:
            out.values[end] = replace(fy, quarter_derived=False)
            if four is not None:
                total = sum(q.value for q in four)
                if abs(total - fy.value) > tolerance * abs(fy.value):
                    out.warnings.append(
                        f"{fy.item}: Σ4q {total:,.0f} ≠ FY {fy.value:,.0f} at {end}"
                    )
        elif four is not None:
            out.values[end] = _summed(four)
    return out
