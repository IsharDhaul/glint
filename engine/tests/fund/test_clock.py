"""Clocks (WT-26 step 1): nothing in the fund reads "today" directly."""

import re
from datetime import UTC, date, datetime
from pathlib import Path

import pytest

import glint.fund
from glint.contracts.protocols import Clock
from glint.fund import clock as ck

CAL = (date(2026, 1, 2), date(2026, 1, 5), date(2026, 1, 6), date(2026, 1, 8))


def test_both_clocks_implement_the_protocol() -> None:
    assert isinstance(ck.SystemClock(CAL), Clock)
    assert isinstance(ck.ReplayClock(CAL, CAL[0]), Clock)


def test_replay_clock_steps_session_by_session() -> None:
    c = ck.ReplayClock(CAL, CAL[0])
    seen = [c.session()]
    while (d := c.advance()) is not None:
        seen.append(d)
    assert seen == list(CAL)
    assert c.advance() is None and c.session() == CAL[-1]
    assert c.now() == datetime(2026, 1, 8, 21, 0, tzinfo=UTC)
    c.set(CAL[1])
    assert c.session() == CAL[1]
    with pytest.raises(ck.ClockError):
        c.set(date(2026, 1, 7))  # not a session
    with pytest.raises(ck.ClockError):
        ck.ReplayClock(CAL, date(2026, 1, 3))


def test_system_clock_is_the_latest_session_on_or_before_today(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    c = ck.SystemClock(CAL)
    monkeypatch.setattr(c, "now", lambda: datetime(2026, 1, 7, 15, tzinfo=UTC))
    assert c.session() == date(2026, 1, 6)
    monkeypatch.setattr(c, "now", lambda: datetime(2026, 1, 1, tzinfo=UTC))
    with pytest.raises(ck.ClockError):
        c.session()
    with pytest.raises(ck.ClockError):
        ck.SystemClock(())


def test_next_weekday_skips_the_weekend() -> None:
    assert ck.next_weekday(date(2026, 1, 2)) == date(2026, 1, 5)  # Fri -> Mon
    assert ck.next_weekday(date(2026, 1, 5)) == date(2026, 1, 6)


TODAY = re.compile(
    r"date\.today\(|datetime\.now\(|datetime\.utcnow\(|time\.time\(|datetime\.today\("
)


def test_nothing_in_the_fund_reads_today_except_the_clock() -> None:
    root = Path(glint.fund.__file__).parent
    offenders = [
        p.name
        for p in sorted(root.rglob("*.py"))
        if p.name != "clock.py" and TODAY.search(p.read_text())
    ]
    assert offenders == []
