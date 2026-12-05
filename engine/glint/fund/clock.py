"""Clocks (WT-26 step 1). Nothing in the fund reads "today" directly: it asks a `Clock`.

- `SystemClock`: live. `now()` is the wall clock; `session()` is the latest session in the
  calendar on or before today's date, i.e. the latest close the build knows about.
- `ReplayClock`: steps through a calendar one session at a time, so the same fund code runs over
  past sessions exactly as it would have run live.

The session calendar is the benchmark's sessions in the build (`glint.fund.prices`): a day is a
trading session if SPY has a close that day.
"""

import bisect
from collections.abc import Sequence
from datetime import UTC, date, datetime, time, timedelta

from glint.core.errors import GlintError

SESSION_CLOSE_UTC = time(21, 0)
"""A replayed session's `now()`: 16:00 New York in winter (21:00 UTC). Only used for display;
the fund's logic reads `session()`."""


class ClockError(GlintError):
    code = "CLOCK"


def _latest_on_or_before(calendar: Sequence[date], day: date) -> date | None:
    i = bisect.bisect_right(calendar, day)
    return calendar[i - 1] if i else None


class SystemClock:
    """The live clock. `calendar` must be sorted (the build's benchmark sessions)."""

    def __init__(self, calendar: Sequence[date]) -> None:
        if not calendar:
            raise ClockError("No sessions in the build: the benchmark has no closes")
        self._calendar = tuple(calendar)

    def now(self) -> datetime:
        return datetime.now(UTC)

    def session(self) -> date:
        found = _latest_on_or_before(self._calendar, self.now().date())
        if found is None:
            raise ClockError("Every session in the build is after today")
        return found


class ReplayClock:
    """A clock that is wherever it's told to be, one session at a time."""

    def __init__(self, calendar: Sequence[date], start: date) -> None:
        self._calendar = tuple(calendar)
        if start not in self._calendar:
            raise ClockError(f"{start} is not a session in the calendar")
        self._i = self._calendar.index(start)

    def now(self) -> datetime:
        return datetime.combine(self.session(), SESSION_CLOSE_UTC, tzinfo=UTC)

    def session(self) -> date:
        return self._calendar[self._i]

    def advance(self) -> date | None:
        """Move to the next session; None (and no move) at the end of the calendar."""
        if self._i + 1 >= len(self._calendar):
            return None
        self._i += 1
        return self._calendar[self._i]

    def set(self, session: date) -> None:
        if session not in self._calendar:
            raise ClockError(f"{session} is not a session in the calendar")
        self._i = self._calendar.index(session)


def next_weekday(day: date) -> date:
    """The weekday after `day`: the expected next session when the calendar doesn't reach it yet
    (live). The fill then happens at the first real session on or after it."""
    d = day + timedelta(days=1)
    while d.weekday() >= 5:
        d += timedelta(days=1)
    return d
