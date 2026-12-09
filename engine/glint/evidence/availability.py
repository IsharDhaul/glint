"""When a filing becomes available to the fund (WT-65 step 2). Pure.

The fund decides after a session's close and its orders fill at the next session's close (D6,
`fund/broker.py`). So evidence is available from the first session whose decisions could have
read it:

- accepted before the close (16:00 New York, `config/evidence.yaml`) on a session day: that
  session;
- accepted at or after the close, or on a day that isn't a session: the next session;
- no acceptance time (a date-only item): the next session after its date. Without a time, the
  item can't be shown to have come out before the close, so it never counts for that day.

The calendar is the broker's own: `fund/prices.PriceBook` (the build's benchmark sessions) with
its `is_session` and `next_session`, never a second calendar. Past the end of the build's
calendar, the broker expects a weekday to be a session (live: the next session isn't in the
build yet; `clock.next_weekday`), and this rule does the same, so the two never disagree about
which session comes next. Before the calendar's first session (a `--since` older than the build's
price history) the same weekday rule applies, and the reason says the calendar didn't reach that
far: the calendar's first session would otherwise stand in for every older filing.

Never backdated: `available_from` is on or after the New York date of acceptance.
"""

from dataclasses import dataclass
from datetime import date, datetime
from typing import Protocol

from glint.evidence.config import AvailabilityRules
from glint.fund.clock import next_weekday


class SessionCalendar(Protocol):
    """What the rule reads from the broker's calendar (`PriceBook` satisfies it)."""

    def is_session(self, day: date) -> bool: ...

    def next_session(self, day: date) -> date: ...

    @property
    def calendar(self) -> tuple[date, ...]: ...

    @property
    def latest(self) -> date: ...


@dataclass(frozen=True)
class Calendar:
    sessions: SessionCalendar
    source: str  # e.g. "build 20261209-…: SPY sessions through 2026-12-08"


def _before(cal: SessionCalendar, day: date) -> bool:
    return day < cal.calendar[0]


def _is_session(cal: SessionCalendar, day: date) -> bool:
    """A session in the calendar; outside it, a weekday (past its end: the broker's live
    expectation; before its start: the same rule, flagged in the reason)."""
    if day > cal.latest or _before(cal, day):
        return day.weekday() < 5
    return cal.is_session(day)


def _next_session(cal: SessionCalendar, day: date) -> date:
    if _before(cal, day):
        nxt = next_weekday(day)
        return nxt if nxt < cal.calendar[0] else cal.next_session(day)
    return cal.next_session(day)


def available_from(
    accepted_at: datetime | None, filing_date: date, cal: SessionCalendar, rules: AvailabilityRules
) -> tuple[date, str]:
    """(first session that may use the item, why in words)."""
    if not cal.calendar:
        raise ValueError("the session calendar is empty")
    close = rules.close.strftime("%H:%M")
    flag = ""
    if accepted_at is None:
        if _before(cal, filing_date):
            flag = f" (before the calendar's first session {cal.calendar[0]}: weekdays assumed)"
        return (
            _next_session(cal, filing_date),
            f"date only ({filing_date.isoformat()}): the next session{flag}",
        )
    if accepted_at.tzinfo is None:
        raise ValueError("accepted_at must be timezone-aware")
    local = accepted_at.astimezone(rules.zone)
    day, at = local.date(), local.strftime("%H:%M:%S")
    when = f"accepted {day.isoformat()} {at} New York"
    if _before(cal, day):
        flag = f" (before the calendar's first session {cal.calendar[0]}: weekdays assumed)"
    if not _is_session(cal, day):
        return _next_session(cal, day), f"{when}, not a session: the next session{flag}"
    if local.time() < rules.close:
        return day, f"{when}, before the {close} close: that session{flag}"
    return _next_session(cal, day), f"{when}, at or after the {close} close: the next session{flag}"
