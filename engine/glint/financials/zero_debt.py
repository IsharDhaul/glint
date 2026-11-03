"""Zero total debt from positive evidence on the balance sheet. Pure.

A missing debt tag is never evidence of no debt (principle 3). `total_debt` = 0 is derived for a
balance-sheet date only when the filing that first reported that date proves it:

1. the filing is a 10-K/10-Q (`zero_debt_forms`) and tags undimensioned `Liabilities`;
2. no debt tag (a debt line item's, or an `evidence_tags.debt_lines` tag such as notes payable,
   convertible notes, credit lines, finance leases, maturity schedules) has a nonzero value at that
   date in any filing;
3. the filing's non-debt liability lines (`evidence_tags.liability_lines`) add up exactly to
   `Liabilities`, and, when `LiabilitiesCurrent` is tagged, a subset of the current ones adds up
   exactly to it and the rest to `Liabilities − LiabilitiesCurrent`;
4. no interest expense was reported for a period ending in the year before (debt repaid shortly
   before the date, or a facility in use, would show there).

companyfacts carries no custom-extension or dimensional facts. A debt line tagged that way (GM's
dimensional debt, PCAR's custom tags) is absent from the sum, which then falls short of
`Liabilities`: no proof. A line that equals the sum of two or three other candidates (a roll-up
such as `OperatingLeaseLiability` next to its current and non-current parts) is dropped before the
search, so one fact can't be counted twice. Dropping candidates only removes solutions.
"""

from collections.abc import Iterable, Sequence
from datetime import date, timedelta
from itertools import combinations

from glint.contracts.enums import LineItem, Taxonomy
from glint.financials.concepts import ZeroDebtRule
from glint.financials.facts import Fact
from glint.financials.periods import Period
from glint.financials.select import Value

Line = tuple[str, int]


def _sums(part: Sequence[Line]) -> dict[int, list[tuple[str, ...]]]:
    out: dict[int, list[tuple[str, ...]]] = {}
    for r in range(len(part) + 1):
        for combo in combinations(part, r):
            out.setdefault(sum(v for _, v in combo), []).append(tuple(t for t, _ in combo))
    return out


def subsets_summing_to(lines: Sequence[Line], target: int) -> list[tuple[str, ...]]:
    """Every subset of `lines` whose values add up exactly to `target` (meet in the middle)."""
    half = len(lines) // 2
    left, right = _sums(lines[:half]), _sums(lines[half:])
    return [a + b for s, la in left.items() for a in la for b in right.get(target - s, [])]


def drop_rollups(lines: Sequence[Line]) -> list[Line]:
    """Drop every line equal to the sum of 2 or 3 other lines (a roll-up of disclosed parts)."""
    keep = list(lines)
    for tag, value in sorted(lines, key=lambda x: -abs(x[1])):
        others = [x for x in keep if x[0] != tag]
        if any(
            sum(v for _, v in combo) == value for r in (2, 3) for combo in combinations(others, r)
        ):
            keep = others
    return keep


def _current(tag: str) -> bool:
    return not tag.endswith("Noncurrent")


def _noncurrent(tag: str) -> bool:
    return tag.endswith("Noncurrent") or not tag.endswith("Current")


def itemize(
    lines: Sequence[Line], total: int, current_total: int | None, max_lines: int
) -> tuple[str, ...] | None:
    """The shortest set of lines that adds up to the balance sheet's totals, or None."""
    cands = drop_rollups([x for x in lines if x[1] != 0])
    if current_total is None:
        if len(cands) > max_lines:
            return None
        found = subsets_summing_to(cands, total)
    else:
        cur = [x for x in cands if _current(x[0])]
        if len(cur) > max_lines:
            return None
        found: list[tuple[str, ...]] = []
        for c in subsets_summing_to(cur, current_total):
            rest = [x for x in cands if x[0] not in c and _noncurrent(x[0])]
            if len(rest) > max_lines:
                return None
            found += [c + n for n in subsets_summing_to(rest, total - current_total)]
    return min(found, key=lambda s: (len(s), s)) if found else None


def zero_debt(facts: Iterable[Fact], at: date, currency: str, rule: ZeroDebtRule) -> Value | None:
    """`total_debt` = 0 at `at` (derived), with the balance-sheet lines that prove it; else None."""
    gaap = [f for f in facts if f.taxonomy is Taxonomy.US_GAAP and f.unit == currency]
    instants = [f for f in gaap if f.start is None and f.end == at]
    if any(f.tag in rule.debt_lines and f.val != 0 for f in instants):
        return None
    since = at - timedelta(days=rule.interest_lookback_days)
    if any(
        f.tag in rule.interest and f.start is not None and since < f.end <= at and f.val > 0
        for f in gaap
    ):
        return None
    liab = [f for f in instants if f.tag == "Liabilities" and f.form in rule.forms]
    if not liab:
        return None
    first = min(liab, key=lambda f: (f.filed, f.accn))
    vals: dict[str, int] = {}
    for f in instants:
        if f.accn != first.accn:
            continue
        v = round(f.val)
        if vals.setdefault(f.tag, v) != v:  # one filing, two values for a tag: no proof
            return None
    total, current = vals["Liabilities"], vals.get("LiabilitiesCurrent")
    if total <= 0:
        return None
    lines = [(t, v) for t, v in sorted(vals.items()) if t in rule.liability_lines]
    found = itemize(lines, total, current, rule.max_lines)
    if found is None:
        return None
    shown = " + ".join(f"{t} {vals[t]:,}" for t in found)
    current_note = f"; LiabilitiesCurrent {current:,}" if current is not None else ""
    evidence = (
        f"no debt: Liabilities {total:,}{current_note} = {shown}, no debt line, "
        f"no debt tag and no interest expense in the year to {at} ({first.form} {first.accn})"
    )
    return Value(
        item=LineItem.TOTAL_DEBT,
        period=Period(end=at),
        value=0.0,
        unit=currency,
        source_tag=None,
        source_accn=first.accn,
        filed=first.filed,
        first_filed_value=0.0,
        first_filed_date=first.filed,
        derived=True,
        inputs=(evidence,),
        lineage="zero_debt",
    )
