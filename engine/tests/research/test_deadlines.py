"""The next SEC filing deadline: SEC rules applied to filed periods (WT-29 catalysts)."""

from datetime import date
from typing import Any

import pytest

from glint.research.deadlines import filer_class, next_filing

AS_OF = date(2026, 12, 4)
LAF = "Large accelerated filer"


def nf(last: date | None, fye: str | None, category: str | None = LAF, **kw: Any):
    args: dict[str, Any] = {
        "last_period_end": last,
        "last_accession": "0000000001-26-000001",
        "last_filed": None,
        "fiscal_year_end": fye,
        "filer_category": category,
        "is_foreign_filer": False,
        "as_of": AS_OF,
    }
    args.update(kw)
    return next_filing(**args)


def test_calendar_filer_next_10k() -> None:
    got, why = nf(date(2026, 9, 30), "1231")
    assert why is None and got is not None
    assert (got.form, got.period_end, got.deadline) == (
        "10-K",
        date(2026, 12, 31),
        date(2027, 3, 1),
    )
    assert got.days == (date(2027, 3, 1) - AS_OF).days and not got.weekly


def test_52_53_week_filer_next_10k() -> None:
    """ADBE-shaped: quarter ended 2026-08-28, fiscal year ends late November."""
    got, _ = nf(date(2026, 8, 28), "1127")
    assert got is not None and got.weekly
    assert (got.form, got.period_end, got.deadline) == (
        "10-K",
        date(2026, 11, 27),
        date(2027, 1, 26),
    )
    assert "53-week" in got.describe()


def test_accelerated_filer_next_10q() -> None:
    got, _ = nf(date(2026, 3, 31), "1231", "Accelerated filer | Smaller reporting company")
    assert got is not None
    assert (got.form, got.deadline) == ("10-Q", date(2026, 8, 9))
    assert got.days < 0 and "isn't in this build" in got.describe()


@pytest.mark.parametrize(
    ("category", "cls"),
    [
        ("Large accelerated filer", "large accelerated"),
        ("Large Accelerated | Well Known Seasoned Issuer", "large accelerated"),
        ("Accelerated filer | Emerging growth company", "accelerated"),
        ("Non-accelerated filer | Smaller reporting company", "non-accelerated"),
        ("Smaller reporting company", "non-accelerated"),
        ("synthetic", None),
        (None, None),
    ],
)
def test_filer_class(category: str | None, cls: str | None) -> None:
    assert filer_class(category) == cls


def test_non_accelerated_10k_is_90_days() -> None:
    got, _ = nf(date(2026, 9, 30), "1231", "Non-accelerated filer")
    assert got is not None and got.deadline == date(2027, 3, 31)


@pytest.mark.parametrize(
    ("kw", "reason"),
    [
        ({"is_foreign_filer": True}, "foreign"),
        ({"last_period_end": None}, "no filed period"),
        ({"filer_category": None}, "deadline class"),
        ({"fiscal_year_end": None}, "fiscal year end"),
        ({"as_of": None}, "fundamentals date"),
    ],
)
def test_null_with_a_reason(kw: dict[str, Any], reason: str) -> None:
    args: dict[str, Any] = {"last": date(2026, 9, 30), "fye": "1231", "category": LAF}
    for name, key in (
        ("last_period_end", "last"),
        ("fiscal_year_end", "fye"),
        ("filer_category", "category"),
    ):
        if name in kw:
            args[key] = kw.pop(name)
    got, why = nf(args["last"], args["fye"], args["category"], **kw)
    assert got is None and why is not None and reason in why


def test_month_end_fiscal_year_with_friday_quarters() -> None:
    """KO-shaped: quarters end on Fridays, but the fiscal year ends on Dec 31 (cover: 1231)."""
    got, _ = nf(date(2026, 10, 2), "1231")
    assert got is not None and not got.weekly
    assert (got.form, got.period_end, got.deadline) == (
        "10-K",
        date(2026, 12, 31),
        date(2027, 3, 1),
    )


def test_friday_quarters_after_a_month_end_year_are_an_estimate() -> None:
    """KO, Q1 after the Dec 31 year end: quarters end on Fridays, so the date is 'about'."""
    got, _ = nf(date(2024, 12, 31), "1231", recent_period_ends=[date(2024, 9, 27)])
    assert got is not None and got.form == "10-Q" and got.weekly
    assert "about" in got.describe()


def test_a_saturday_quarter_on_the_30th_is_still_weekly() -> None:
    """AAPL 2018: Q3 ended Saturday 2018-06-30; the year ended 2018-09-29, not 09-30."""
    got, _ = nf(
        date(2018, 6, 30), "0929", recent_period_ends=[date(2017, 12, 30), date(2018, 3, 31)],
        as_of=date(2018, 8, 1),
    )  # fmt: skip
    assert got is not None and got.weekly
    assert (got.form, got.period_end, got.deadline) == (
        "10-K",
        date(2018, 9, 29),
        date(2018, 11, 28),
    )
