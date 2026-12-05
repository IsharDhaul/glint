"""The next SEC filing deadline (WT-29 catalysts): a rule applied to filed facts, never a guess.

The deadlines are SEC rules, not tuning thresholds: Form 10-K General Instruction A(2) (60, 75 or
90 days after the fiscal year end for large accelerated, accelerated and other filers) and Form
10-Q General Instruction A.1 (40, 40 or 45 days after the quarter end). They're cited here so
the number has its source beside it (decisions/WT-29.md).

The next period end is worked out from the latest period the build has filings for, and the
company's recent period ends tell month-end quarters from weekly ones:

- a calendar month-end filer's next quarter ends three months later, on the month's last day;
- a 52/53-week filer's next quarter ends 13 weeks later (a 53-week year moves it a week; the
  text says so), except that a fiscal year stated as a month-end (KO's 1231) ends on that date
  even when the company's quarters end on Fridays.

The form is a 10-K when that period end falls within FY_END_WINDOW_DAYS of the fiscal year end
the company files on its cover (`companies.fiscal_year_end`, MMDD), else a 10-Q. Foreign filers
(20-F, 40-F, 6-K) are left out: their deadlines follow other rules, so the value is null with a
reason. A deadline that falls on a weekend or holiday moves to the next business day; that isn't
applied, and the text says so.
"""

import calendar
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Literal

FilerClass = Literal["large accelerated", "accelerated", "non-accelerated"]

TEN_K_DAYS: dict[FilerClass, int] = {
    "large accelerated": 60,
    "accelerated": 75,
    "non-accelerated": 90,
}
TEN_Q_DAYS: dict[FilerClass, int] = {
    "large accelerated": 40,
    "accelerated": 40,
    "non-accelerated": 45,
}
TEN_K_RULE = "Form 10-K General Instruction A(2)"
TEN_Q_RULE = "Form 10-Q General Instruction A.1"
WEEKS_PER_QUARTER = 13
RECENT_PERIODS = 4  # period ends looked at to tell weekly quarters from month-end ones
FY_END_WINDOW_DAYS = 7  # a 52/53-week year ends within a week of its stated MMDD
FEBRUARY, FEBRUARY_28 = 2, 28  # "0228" names February's last day in any year


def filer_class(category: str | None) -> FilerClass | None:
    """The deadline class from the cover-page filer category, e.g. "Large accelerated filer"."""
    if not category:
        return None
    first = category.split("|")[0].strip().lower()
    if first.startswith("large accelerated"):
        return "large accelerated"
    if first.startswith("accelerated"):
        return "accelerated"
    if first.startswith(("non-accelerated", "smaller reporting", "emerging growth")):
        return "non-accelerated"
    return None


def _month_end(d: date) -> bool:
    return d.day == calendar.monthrange(d.year, d.month)[1]


def _add_months_end(d: date, months: int) -> date:
    y, m = divmod(d.month - 1 + months, 12)
    year, month = d.year + y, m + 1
    return date(year, month, calendar.monthrange(year, month)[1])


def _near_fy_end(d: date, mmdd: str) -> bool:
    try:
        month, day = int(mmdd[:2]), int(mmdd[2:])
    except ValueError:
        return False
    for year in (d.year - 1, d.year, d.year + 1):
        try:
            fy = date(year, month, min(day, calendar.monthrange(year, month)[1]))
        except ValueError:
            continue
        if abs((d - fy).days) <= FY_END_WINDOW_DAYS:
            return True
    return False


def _stated_fy_end(near: date, mmdd: str) -> date | None:
    """The stated fiscal year end nearest `near`, if it's a calendar month's last day."""
    try:
        month, day = int(mmdd[:2]), int(mmdd[2:])
    except ValueError:
        return None
    best: date | None = None
    for year in (near.year - 1, near.year, near.year + 1):
        last = calendar.monthrange(year, month)[1]
        if day != last and not (month == FEBRUARY and day == FEBRUARY_28):
            continue
        d = date(year, month, last)
        if best is None or abs((d - near).days) < abs((best - near).days):
            best = d
    return best


@dataclass(frozen=True)
class NextFiling:
    form: Literal["10-K", "10-Q"]
    period_end: date  # the next period's end, worked out as the module says
    weekly: bool  # True: 52/53-week calendar, so the period end may move a week
    deadline: date
    days: int  # from the build's fundamentals date to the deadline (negative: passed)
    filer: FilerClass
    rule: str
    last_period_end: date
    last_accession: str | None
    last_filed: date | None

    def describe(self) -> str:
        days_after = (self.deadline - self.period_end).days
        when = (
            f"due by {self.deadline.isoformat()}"
            if self.days >= 0
            else f"was due by {self.deadline.isoformat()} and isn't in this build"
        )
        period = (
            f"the period ending about {self.period_end.isoformat()} (13 weeks after "
            f"{self.last_period_end.isoformat()}; a 53-week year moves it a week)"
            if self.weekly
            else f"the period ending {self.period_end.isoformat()}"
        )
        return (
            f"The next {self.form} is {when}: {days_after} days after {period}, for a "
            f"{self.filer} filer ({self.rule}). A weekend or holiday moves it to the next "
            "business day."
        )


def next_filing(
    *,
    last_period_end: date | None,
    last_accession: str | None,
    last_filed: date | None,
    fiscal_year_end: str | None,
    filer_category: str | None,
    is_foreign_filer: bool,
    as_of: date | None,
    recent_period_ends: list[date] | None = None,
) -> tuple[NextFiling | None, str | None]:
    """(the next deadline, None) or (None, why it isn't stated)."""
    if is_foreign_filer:
        return None, "foreign filers (20-F, 40-F) follow other deadlines; not worked out"
    if last_period_end is None:
        return None, "no filed period in this build to count from"
    if as_of is None:
        return None, "the build has no fundamentals date to count from"
    filer = filer_class(filer_category)
    if filer is None:
        return None, f"filer category {filer_category!r} doesn't name a deadline class"
    if not fiscal_year_end:
        return None, "no fiscal year end on the company's cover page"
    # Weekly quarters if any recent period end isn't a month's last day: one date can mislead
    # (KO's year ends Dec 31 but its quarters on Fridays; AAPL's Saturday can fall on the 30th).
    ends: set[date] = {*(recent_period_ends or []), last_period_end}
    recent = sorted(d for d in ends if d <= last_period_end)[-RECENT_PERIODS:]
    weekly = any(not _month_end(d) for d in recent)
    period = (
        last_period_end + timedelta(weeks=WEEKS_PER_QUARTER)
        if weekly
        else _add_months_end(last_period_end, 3)
    )
    annual = _near_fy_end(period, fiscal_year_end)
    if annual and weekly and (stated := _stated_fy_end(period, fiscal_year_end)) is not None:
        # A month-end fiscal year (KO: 1231) ends on that date even when its quarters end on
        # Fridays; only a true 52/53-week year (AAPL: 0925, ADBE: 1127) keeps the estimate.
        period, weekly = stated, False
    days_after = TEN_K_DAYS[filer] if annual else TEN_Q_DAYS[filer]
    deadline = period + timedelta(days=days_after)
    return (
        NextFiling(
            form="10-K" if annual else "10-Q",
            period_end=period,
            weekly=weekly,
            deadline=deadline,
            days=(deadline - as_of).days,
            filer=filer,
            rule=TEN_K_RULE if annual else TEN_Q_RULE,
            last_period_end=last_period_end,
            last_accession=last_accession,
            last_filed=last_filed,
        ),
        None,
    )
