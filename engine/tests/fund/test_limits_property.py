"""Property tests for the limit checker (WT-22 "Done when").

For random books, proposals and mandates:
1. an order filled at the checked maximum never breaks a limit;
2. the maximum is the largest passing size to 0.01 percentage points: one step of 0.0001
   further in the proposal's direction breaks a limit (unless the maximum is already 0% or 100%);
3. when `check` says a proposal passes, filling it at its proposed size breaks nothing.

The fill below is written from the mandate's words, independently of `limits.py`'s internals, so
the test checks the checker instead of repeating it. It shares only `order_quantity`, the size to
shares conversion that the paper broker also uses.
"""

from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, timedelta

from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from glint.contracts.enums import Direction, LimitStage, Sector
from glint.contracts.fund import Mandate, MandateLimits
from glint.contracts.room import LimitCheck
from glint.fund import limits as lc

STEP = 1e-4  # 0.01 percentage points
EPS = 1e-12  # float noise only: the checker rounds its maximum 1e-6 inside the limit
CAL = tuple(date(2026, 11, 2) + timedelta(days=i) for i in range(15))
SECTORS = (Sector.TECHNOLOGY, Sector.ENERGY, Sector.HEALTH_CARE)
TICKERS = ("AAA", "BBB", "CCC", "DDD", "EEE", "FFF")


@dataclass(frozen=True)
class Case:
    book: lc.Book
    trade: lc.ProposedTrade
    prices: lc.Prices
    mandate: Mandate


@st.composite
def cases(draw: st.DrawFn) -> Case:
    limits = MandateLimits(
        single_name_max=draw(st.floats(0.03, 0.4)),
        sector_max=draw(st.floats(0.1, 0.7)),
        cash_floor=draw(st.floats(0.0, 0.2)),
        order_max_adv_fraction=draw(st.floats(0.001, 0.05)),
        daily_turnover_max=draw(st.floats(0.02, 0.6)),
        allow_shorts=False,
        stale_price_max_sessions=draw(st.integers(0, 3)),
        drawdown_brake=draw(st.floats(-0.3, -0.05)),
        slippage_bps=draw(st.sampled_from([0.0, 1.0, 5.0, 25.0])),
        commission_per_order=draw(st.sampled_from([0.0, 0.0, 1.0, 20.0, 5_000.0])),
    )
    held = draw(st.lists(st.sampled_from(TICKERS), unique=True, max_size=5))
    holdings = tuple(
        lc.Holding(
            t,
            draw(st.sampled_from(SECTORS)),
            draw(st.floats(1, 20_000)),
            draw(st.floats(1, 500)),
        )
        for t in held
    )
    cash = draw(st.floats(0, 2_000_000))
    nav0 = cash + sum(h.quantity * h.close for h in holdings)
    if nav0 <= 1:
        cash += 100_000
        nav0 += 100_000
    ticker = draw(st.sampled_from(TICKERS))
    current = next((h for h in holdings if h.ticker == ticker), None)
    sector = current.sector if current else draw(st.sampled_from(SECTORS))
    close = current.close * draw(st.floats(0.8, 1.25)) if current else draw(st.floats(1, 500))
    adv = draw(st.floats(10_000, 500_000_000))
    age = draw(st.sampled_from([0, 0, 0, 0, 1, 2, 3]))  # mostly fresh: stale draws prove less
    book = lc.Book(
        cash=cash,
        holdings=holdings,
        peak_nav=nav0 * draw(st.sampled_from([0.9, 1.0, 1.0, 1.05, 1.1, 1.4])),
        traded_today=nav0 * draw(st.sampled_from([0.0, 0.0, 0.05, 0.15])),
    )
    trade = lc.ProposedTrade(ticker, sector, Direction.LONG, draw(st.floats(0.0, 0.6)))
    prices = lc.Prices(
        session=CAL[-1],
        calendar=CAL,
        quotes={ticker: lc.Quote(close=close, close_date=CAL[-1 - age], adv=adv)},
    )
    mandate = Mandate(
        fund_id="f", version=1, limits=limits, created_at=datetime(2026, 12, 1, tzinfo=UTC)
    )
    return Case(book, trade, prices, mandate)


def breaks(case: Case, size: float) -> list[str]:
    """Fill an order to `size` at the reference close (plus slippage and commission) and say
    which limits the fund would break. A limit already broken may stay broken if the order
    moves it the right way."""
    m = case.mandate.limits
    t = case.trade.ticker
    quote = case.prices.quotes[t]
    assert quote.close is not None and quote.close_date is not None
    p = quote.close
    value = {h.ticker: h.quantity * h.close for h in case.book.holdings}
    sector = {h.ticker: h.sector for h in case.book.holdings} | {t: case.trade.sector}
    held = next((h.quantity for h in case.book.holdings if h.ticker == t), 0.0)
    value[t] = held * p
    nav = case.book.cash + sum(value.values())

    q = lc.order_quantity(case.book, t, p, size)
    if q == 0:
        return []  # no order fills, so the order breaks nothing (an old breach isn't its doing)
    s = m.slippage_bps / 10_000
    cash = case.book.cash
    if q > 0:
        cash -= q * p * (1 + s) + m.commission_per_order
    elif q < 0:
        cash += -q * p * (1 - s) - m.commission_per_order
    after = dict(value)
    after[t] = (held + q) * p
    nav_after = cash + sum(after.values())
    if nav_after <= 0 or cash < 0:
        return ["cash_floor"]  # the fund can't pay for the order

    def sector_weight(values: dict[str, float], total: float) -> float:
        return sum(v for k, v in values.items() if sector[k] == case.trade.sector) / total

    out: list[str] = []
    name_before, name_after = value[t] / nav, after[t] / nav_after
    if name_after > m.single_name_max + EPS and not name_after < name_before:
        out.append("single_name")
    sec_before, sec_after = sector_weight(value, nav), sector_weight(after, nav_after)
    if sec_after > m.sector_max + EPS and not sec_after < sec_before:
        out.append("sector")
    cash_before, cash_after = case.book.cash / nav, cash / nav_after
    if cash_after < m.cash_floor - EPS and not cash_after > cash_before:
        out.append("cash_floor")
    assert quote.adv is not None
    if abs(q) * p / quote.adv > m.order_max_adv_fraction + EPS:
        out.append("order_vs_adv")
    if (case.book.traded_today + abs(q) * p) / nav > m.daily_turnover_max + EPS:
        out.append("daily_turnover")
    assert m.stale_price_max_sessions is not None
    age = CAL.index(case.prices.session) - CAL.index(quote.close_date)
    if age > m.stale_price_max_sessions:
        out.append("stale_price")
    if held + q < -EPS:
        out.append("no_shorts")
    peak = max(case.book.peak_nav, nav)
    if q > 0 and nav / peak - 1 <= m.drawdown_brake:
        out.append("drawdown_brake")
    return out


def _check(case: Case) -> LimitCheck:
    return lc.check(case.book, case.trade, case.prices, case.mandate, LimitStage.PROPOSAL)


FAST = settings(
    max_examples=400, deadline=None, database=None, suppress_health_check=[HealthCheck.too_slow]
)


@FAST
@given(cases())
def test_filling_at_the_checked_maximum_never_breaks_a_limit(case: Case) -> None:
    c = _check(case)
    assert breaks(case, c.max_size) == [], c.max_size
    p = case.prices.quotes[case.trade.ticker].close
    assert p is not None
    if lc.order_quantity(case.book, case.trade.ticker, p, c.max_size) != 0:
        at_max = replace(case, trade=replace(case.trade, size=c.max_size))
        assert _check(at_max).passed  # the checker agrees its own maximum passes


@FAST
@given(cases())
def test_the_maximum_is_the_largest_passing_size_to_a_hundredth_of_a_point(case: Case) -> None:
    c = _check(case)
    p = case.prices.quotes[case.trade.ticker].close
    assert p is not None
    held = next((h.quantity for h in case.book.holdings if h.ticker == case.trade.ticker), 0.0)
    nav = case.book.cash + sum(
        h.quantity * (p if h.ticker == case.trade.ticker else h.close) for h in case.book.holdings
    )
    current = held * p / nav
    if case.trade.size == current:
        return
    if case.trade.size > current:
        assert c.max_size >= current - EPS
        if c.max_size + STEP <= 1.0:
            assert breaks(case, c.max_size + STEP) != [], c.max_size
    else:
        assert c.max_size <= current + EPS
        if c.max_size - STEP >= 0.0:
            assert breaks(case, c.max_size - STEP) != [], c.max_size


@FAST
@given(cases())
def test_a_passing_proposal_breaks_nothing_when_filled(case: Case) -> None:
    c = _check(case)
    if c.passed:
        assert breaks(case, case.trade.size) == []
    else:
        p = case.prices.quotes[case.trade.ticker].close
        assert p is not None
        no_order = lc.order_quantity(case.book, case.trade.ticker, p, case.trade.size) == 0
        # A refusal is right, or the size sits on the limit itself, where the checker's exact
        # comparison fails closed: it never blocks a size more than 0.01 pp inside the limits.
        on_the_edge = abs(case.trade.size - c.max_size) <= STEP
        assert breaks(case, case.trade.size) != [] or no_order or on_the_edge


@FAST
@given(cases())
def test_the_checker_is_pure(case: Case) -> None:
    a, b = _check(case), _check(case)
    assert a == b


@FAST
@given(cases())
def test_a_short_never_passes_and_trades_nothing(case: Case) -> None:
    short = replace(case, trade=replace(case.trade, direction=Direction.SHORT))
    c = _check(short)
    assert not c.passed
    p = case.prices.quotes[case.trade.ticker].close
    assert p is not None
    assert lc.order_quantity(case.book, case.trade.ticker, p, c.max_size) == 0


@FAST
@given(cases(), st.sampled_from(["close", "adv", "sector"]))
def test_without_a_price_volume_or_sector_no_buy_passes(case: Case, missing: str) -> None:
    t = case.trade.ticker
    q = case.prices.quotes[t]
    if missing == "sector":
        if any(h.ticker == t for h in case.book.holdings):
            return  # a held name's sector comes from the book
        case = replace(case, trade=replace(case.trade, sector=None))
    else:
        q = replace(q, **{missing: None})
        case = replace(case, prices=replace(case.prices, quotes={t: q}))
    c = _check(case)
    held = next((h.quantity for h in case.book.holdings if h.ticker == t), 0.0)
    close = (
        q.close
        if q.close is not None
        else next((h.close for h in case.book.holdings if h.ticker == t), 1.0)
    )
    nav = case.book.cash + sum(
        h.quantity * (close if h.ticker == t else h.close) for h in case.book.holdings
    )
    current = held * close / nav
    if case.trade.size > current + 1e-9:  # a real buy, not float noise
        assert not c.passed
        assert c.max_size == current
