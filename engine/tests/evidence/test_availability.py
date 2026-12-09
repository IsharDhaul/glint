"""The availability rule (WT-65 step 2) on the broker's own calendar: never backdated."""

from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from hypothesis import given
from hypothesis import strategies as st

from glint.evidence.availability import available_from
from glint.evidence.config import load_config
from tests.evidence.conftest import CALENDAR_END, price_book

NY = ZoneInfo("America/New_York")
RULES = load_config().availability
BOOK = price_book()


def ny(day: str, hh: int, mm: int, ss: int = 0) -> datetime:
    d = date.fromisoformat(day)
    return datetime(d.year, d.month, d.day, hh, mm, ss, tzinfo=NY)


def test_before_the_close_is_that_session() -> None:
    day, why = available_from(ny("2026-09-10", 15, 59, 59), date(2026, 9, 10), BOOK, RULES)
    assert day == date(2026, 9, 10)
    assert "before the 16:00 close: that session" in why


def test_at_the_close_is_the_next_session() -> None:
    day, why = available_from(ny("2026-09-10", 16, 0), date(2026, 9, 10), BOOK, RULES)
    assert day == date(2026, 9, 11)
    assert "at or after the 16:00 close" in why


def test_adbe_q3_release_utc_acceptance_is_read_in_new_york() -> None:
    """EDGAR's acceptanceDateTime 2026-09-10T20:06:14Z is 16:06:14 New York (the index page)."""
    accepted = datetime(2026, 9, 10, 20, 6, 14, tzinfo=UTC)
    day, why = available_from(accepted, date(2026, 9, 10), BOOK, RULES)
    assert day == date(2026, 9, 11)
    assert "accepted 2026-09-10 16:06:14 New York" in why


def test_winter_offset_is_five_hours() -> None:
    """20:30Z is 15:30 in New York in December (EST), before the close."""
    accepted = datetime(2025, 12, 5, 20, 30, tzinfo=UTC)
    assert available_from(accepted, date(2025, 12, 5), BOOK, RULES)[0] == date(2025, 12, 5)


def test_friday_after_close_is_monday() -> None:
    assert available_from(ny("2026-09-11", 17, 0), date(2026, 9, 11), BOOK, RULES)[0] == date(
        2026, 9, 14
    )


def test_weekend_and_holiday_go_to_the_next_session() -> None:
    sat = available_from(ny("2026-09-12", 10, 0), date(2026, 9, 12), BOOK, RULES)
    assert sat[0] == date(2026, 9, 14) and "not a session" in sat[1]
    # Labor Day 2026-09-07: the morning is no session; Tuesday is.
    assert available_from(ny("2026-09-07", 9, 0), date(2026, 9, 7), BOOK, RULES)[0] == date(
        2026, 9, 8
    )
    # Wednesday 2026-11-25 after the close skips Thanksgiving (the 26th).
    assert available_from(ny("2026-11-25", 16, 30), date(2026, 11, 25), BOOK, RULES)[0] == date(
        2026, 11, 27
    )


def test_date_only_is_the_next_session_after_its_date() -> None:
    day, why = available_from(None, date(2026, 9, 10), BOOK, RULES)
    assert day == date(2026, 9, 11)
    assert why.startswith("date only (2026-09-10)")


def test_past_the_calendar_a_weekday_is_a_session_as_the_broker_expects() -> None:
    """The build's last session is 2026-12-08; the broker (and this rule) take the next weekday."""
    morning = available_from(ny("2026-12-09", 10, 0), date(2026, 12, 9), BOOK, RULES)
    assert morning[0] == date(2026, 12, 9)
    evening = available_from(ny("2026-12-11", 18, 0), date(2026, 12, 11), BOOK, RULES)
    assert evening[0] == date(2026, 12, 14)
    assert BOOK.next_session(date(2026, 12, 11)) == date(2026, 12, 14)
    assert BOOK.latest == CALENDAR_END


def test_before_the_calendar_weekdays_are_assumed_and_said() -> None:
    """The calendar starts 2025-06-02; a 2024 filing isn't moved to that first session."""
    fri = available_from(ny("2024-03-08", 17, 0), date(2024, 3, 8), BOOK, RULES)
    assert fri[0] == date(2024, 3, 11)
    assert "before the calendar's first session 2025-06-02: weekdays assumed" in fri[1]
    morning = available_from(ny("2024-03-08", 10, 0), date(2024, 3, 8), BOOK, RULES)
    assert morning[0] == date(2024, 3, 8)
    last_friday = available_from(ny("2025-05-30", 17, 0), date(2025, 5, 30), BOOK, RULES)
    assert last_friday[0] == date(2025, 6, 2)
    assert available_from(None, date(2024, 3, 8), BOOK, RULES)[0] == date(2024, 3, 11)


def test_naive_time_is_refused() -> None:
    try:
        naive = datetime(2026, 9, 10, 12, 0)  # noqa: DTZ001 (the case under test)
        available_from(naive, date(2026, 9, 10), BOOK, RULES)
    except ValueError:
        return
    raise AssertionError("a naive time was accepted")


@given(
    st.datetimes(
        min_value=datetime(2025, 6, 2),  # noqa: DTZ001 (hypothesis bounds are naive)
        max_value=datetime(2026, 12, 31),  # noqa: DTZ001
        timezones=st.just(UTC),
    )
)
def test_never_backdated_and_always_a_session(accepted: datetime) -> None:
    """The session is on or after the New York day of acceptance, within a week, and is one
    (past the calendar's end: a weekday). Before the close on a session it is that very day."""
    day, _ = available_from(accepted, accepted.date(), BOOK, RULES)
    local = accepted.astimezone(NY)
    assert day >= local.date()
    assert day - local.date() <= timedelta(days=5)
    assert BOOK.is_session(day) if day <= BOOK.latest else day.weekday() < 5
    on_session = (
        BOOK.is_session(local.date())
        if local.date() <= BOOK.latest
        else (local.date().weekday() < 5)
    )
    if on_session and local.time() < RULES.close:
        assert day == local.date()
    else:
        assert day > local.date()
