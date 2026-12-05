"""What the fund knows about prices: the build's daily bars, splits and session calendar.

Everything comes from one build's `prices_daily` and `price_splits` (D17), so the NAV reads the
same build as every other number, and fund records name that build. Bars are unadjusted;
splits say how to adjust them. Fund prices are price return only (D18).

- **Calendar:** the benchmark's sessions (`config/prices.yaml`, SPY). A day is a trading session
  if SPY closed that day. A name's bar on a day SPY has none is ignored.
- **Mark:** a name is valued at its close that session, or, if it has stopped trading, at its
  last close before it (flagged `frozen`).
"""

import bisect
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date

import duckdb

from glint.contracts.enums import Sector
from glint.fund.clock import next_weekday
from glint.fund.limits import average_daily_dollar_volume
from glint.pipeline.price_bars import load_prices_config


@dataclass(frozen=True)
class Split:
    execution_date: date  # takes effect at this session's open
    split_from: float
    split_to: float

    @property
    def ratio(self) -> float:
        """New shares per old share: 2.0 for a 2-for-1, 0.1 for a 1-for-10 reverse split."""
        return self.split_to / self.split_from


@dataclass(frozen=True)
class Series:
    dates: tuple[date, ...] = ()
    closes: tuple[float, ...] = ()
    volumes: tuple[float | None, ...] = ()
    splits: tuple[Split, ...] = ()


@dataclass(frozen=True)
class CompanyRef:
    cik: str | None
    sector: Sector | None


@dataclass(frozen=True)
class Mark:
    close: float
    close_date: date
    frozen: bool  # the close is from before the session: the name has stopped trading


@dataclass
class PriceBook:
    build_id: str
    benchmark: str
    calendar: tuple[date, ...]
    loader: Callable[[str], Series]
    companies: Callable[[str], CompanyRef] = lambda _t: CompanyRef(None, None)
    _cache: dict[str, Series] = field(default_factory=dict[str, Series])
    _company_cache: dict[str, CompanyRef] = field(default_factory=dict[str, CompanyRef])

    # --- calendar --------------------------------------------------------------------------

    def is_session(self, day: date) -> bool:
        i = bisect.bisect_left(self.calendar, day)
        return i < len(self.calendar) and self.calendar[i] == day

    @property
    def latest(self) -> date:
        return self.calendar[-1]

    def sessions(self, after: date | None, through: date) -> list[date]:
        """Sessions in (after, through]."""
        lo = 0 if after is None else bisect.bisect_right(self.calendar, after)
        hi = bisect.bisect_right(self.calendar, through)
        return list(self.calendar[lo:hi])

    def next_session(self, day: date) -> date:
        """The session after `day`: from the calendar when it reaches that far, otherwise the
        next weekday (live: the fill waits for the first real session on or after it)."""
        i = bisect.bisect_right(self.calendar, day)
        return self.calendar[i] if i < len(self.calendar) else next_weekday(day)

    def first_session_on_or_after(self, day: date) -> date | None:
        i = bisect.bisect_left(self.calendar, day)
        return self.calendar[i] if i < len(self.calendar) else None

    # --- bars -------------------------------------------------------------------------------

    def series(self, ticker: str) -> Series:
        if ticker not in self._cache:
            self._cache[ticker] = self.loader(ticker)
        return self._cache[ticker]

    def has_bars(self, ticker: str) -> bool:
        return bool(self.series(ticker).dates)

    def close(self, ticker: str, session: date) -> float | None:
        """The close on exactly this session; None if the name has no bar that day."""
        s = self.series(ticker)
        i = bisect.bisect_left(s.dates, session)
        return s.closes[i] if i < len(s.dates) and s.dates[i] == session else None

    def mark(self, ticker: str, session: date) -> Mark | None:
        """The close to value the name at on `session`: that day's, or its last before."""
        s = self.series(ticker)
        i = bisect.bisect_right(s.dates, session)
        if i == 0:
            return None
        return Mark(s.closes[i - 1], s.dates[i - 1], frozen=s.dates[i - 1] < session)

    def splits_between(self, ticker: str, after: date | None, through: date) -> list[Split]:
        """Splits effective after `after`'s close, up to and including `through`'s open. A split
        dated on a day that isn't a session (or that SPY skipped) lands at the next session."""
        return [
            x
            for x in self.series(ticker).splits
            if (after is None or after < x.execution_date) and x.execution_date <= through
        ]

    def split_ratio(self, ticker: str, after: date, through: date) -> float:
        """New shares per share held at `after`'s close, by `through`'s close."""
        ratio = 1.0
        for x in self.series(ticker).splits:
            if after < x.execution_date <= through:
                ratio *= x.ratio
        return ratio

    def adv(self, ticker: str, session: date) -> float | None:
        """3-month average daily dollar volume to `session` (WT-22's definition)."""
        s = self.series(ticker)
        i = bisect.bisect_right(s.dates, session)
        bars = [(c, v) for c, v in zip(s.closes[:i], s.volumes[:i], strict=True) if v is not None]
        if len(bars) != i:
            return None
        return average_daily_dollar_volume(bars)

    def company(self, ticker: str) -> CompanyRef:
        if ticker not in self._company_cache:
            self._company_cache[ticker] = self.companies(ticker)
        return self._company_cache[ticker]

    # --- constructors -----------------------------------------------------------------------

    @classmethod
    def from_series(
        cls,
        build_id: str,
        series: Mapping[str, Series],
        companies: Mapping[str, CompanyRef] | None = None,
        benchmark: str = "SPY",
    ) -> "PriceBook":
        """In memory (tests, mocks). The calendar is the benchmark's dates."""
        known = dict(series)
        refs = dict(companies or {})
        return cls(
            build_id=build_id,
            benchmark=benchmark,
            calendar=known[benchmark].dates,
            loader=lambda t: known.get(t, Series()),
            companies=lambda t: refs.get(t, CompanyRef(None, None)),
        )

    @classmethod
    def from_build(
        cls, con: duckdb.DuckDBPyConnection, build_id: str, benchmark: str | None = None
    ) -> "PriceBook":
        """From an open build. Each ticker's bars are read when first asked for."""
        bench = benchmark or default_benchmark()
        cal = tuple(
            r[0]
            for r in con.execute(
                "SELECT date FROM prices_daily WHERE ticker = ? ORDER BY date", [bench]
            ).fetchall()
        )

        def load(ticker: str) -> Series:
            cur = con.cursor()
            rows = cur.execute(
                "SELECT date, close, volume FROM prices_daily WHERE ticker = ? ORDER BY date",
                [ticker],
            ).fetchall()
            rows = [r for r in rows if bisect_contains(cal, r[0])]
            splits = cur.execute(
                "SELECT execution_date, split_from, split_to FROM price_splits"
                " WHERE ticker = ? ORDER BY execution_date",
                [ticker],
            ).fetchall()
            return Series(
                dates=tuple(r[0] for r in rows),
                closes=tuple(float(r[1]) for r in rows),
                volumes=tuple(None if r[2] is None else float(r[2]) for r in rows),
                splits=tuple(Split(d, float(f), float(t)) for d, f, t in splits),
            )

        def company(ticker: str) -> CompanyRef:
            row = (
                con.cursor()
                .execute(
                    "SELECT cik, sector FROM companies WHERE list_contains(tickers, ?)"
                    " ORDER BY (primary_ticker = ?) DESC, cik LIMIT 1",
                    [ticker, ticker],
                )
                .fetchone()
            )
            if row is None:
                return CompanyRef(None, None)
            try:
                sector: Sector | None = Sector(row[1])
            except ValueError:
                sector = None
            return CompanyRef(str(row[0]), sector)

        return cls(build_id=build_id, benchmark=bench, calendar=cal, loader=load, companies=company)


def bisect_contains(seq: Sequence[date], day: date) -> bool:
    i = bisect.bisect_left(seq, day)
    return i < len(seq) and seq[i] == day


def default_benchmark() -> str:
    """The first benchmark in `config/prices.yaml` (SPY): the fund's comparison (D18)."""
    return load_prices_config().benchmarks[0]
