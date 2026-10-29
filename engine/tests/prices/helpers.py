"""Test doubles shared by the price tests."""

from datetime import UTC, date, datetime

from glint.ingest.prices.models import Bar


class FakeClock:
    """A monotonic clock that only moves when something sleeps."""

    def __init__(self) -> None:
        self.t = 0.0
        self.sleeps: list[float] = []

    def __call__(self) -> float:
        return self.t

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.t += seconds


def fixed_now(day: date, hour: int = 15) -> datetime:
    """A UTC instant that falls on `day` in New York."""
    return datetime(day.year, day.month, day.day, hour, 0, tzinfo=UTC)


def bar(ticker: str, day: date, close: float, volume: float = 1000.0) -> Bar:
    return Bar(ticker, day, close, close, close, close, volume, close)
