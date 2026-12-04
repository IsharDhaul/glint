"""The limit checker (WT-22): a pure function that enforces the mandate (principle 11).

`check(book, proposal, prices, mandate, stage)` returns one `LimitResult` per limit, at the
proposed size, and the largest size that passes every limit. It reads no clock, no database and
no network: everything it needs is in its arguments, so the same call at proposal time and again
at decision time gives the same answer for the same inputs. No argument switches a limit off.
The stage is recorded, never used to relax anything.

**Sizes** are target weights: the position's value after the trade as a fraction of NAV before
it (`size` 0.05 = "make this name 5% of the fund"). `order_quantity` turns a size into shares;
the paper broker (WT-26) uses the same function, so the order that fills is the order checked.

**The trade, as checked.** Shares `q = (size × NAV − held × close) / close` at the reference
close (the latest close in `prices`). A buy pays `close × (1 + slippage)` per share plus the
commission; a sell receives `close × (1 − slippage)` less the commission. Positions after the
trade are marked at their closes. The fill comes at the next session's close, which is why the
check runs again at decision time.

**The limits** (thresholds from the mandate; `config/mandate.yaml` for a new fund):

| Limit | Value | Passes when |
|---|---|---|
| single_name | the name's weight after the trade | ≤ limit, or the trade lowers it |
| sector | the name's Glint sector's weight after the trade | ≤ limit, or the trade lowers it |
| cash_floor | cash weight after the trade | ≥ floor, or the trade raises it |
| order_vs_adv | order value ÷ 3-month average daily dollar volume | ≤ limit |
| daily_turnover | (value already traded this session + this order) ÷ NAV | ≤ limit |
| no_shorts | the target position | not short (fund v1: longs and cash, D5) |
| stale_price | sessions since the name's last close | ≤ limit |
| drawdown_brake | NAV ÷ peak NAV − 1 | above the brake, or the trade only sells |

"Or the trade lowers it": a trade may not create or deepen a breach, but a trade that reduces
one (trimming a name that drifted above its limit) is allowed. A value that can't be measured
fails the limit with a reason (principle 3): the checker fails closed.

**The largest passing size** is the furthest target weight in the proposal's direction (up for
a buy, down for a sell) at which every limit passes. It is found by bisection on the limits that
tighten as the order grows, then confirmed against every limit, and rounded toward the current
weight to 1e-6 (0.0001 percentage points), so rounding can only shrink the order. When no trade
in that direction passes, it is the current weight: no trade. A short proposal never passes in
fund v1, so its largest passing size is the current weight.
"""

import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass, field
from datetime import date

from glint.contracts.api import CellNote
from glint.contracts.enums import Direction, LimitId, LimitStage, NoteCode, Sector
from glint.contracts.fund import LimitResult, Mandate, MandateLimits
from glint.contracts.room import LimitCheck

ADV_WINDOW_SESSIONS = 63
""""3-month" average daily dollar volume: the definition of the ADV limit's input (63 sessions,
about three months of trading). A definition, like TTM's four quarters, not a threshold."""

SIZE_STEP = 1e-6
"""Rounding of the largest passing size, toward the current weight (0.0001 pp)."""

NO_ORDER = 1e-12
"""An order worth at most this share of NAV is no order (float noise, not a trade)."""

_BISECTION_STEPS = 80  # [0, 1] halved 80 times: far below SIZE_STEP


class LimitInputError(ValueError):
    """Inputs the checker can't reason about at all (a negative NAV, a duplicate holding)."""


# --- Inputs -------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Holding:
    ticker: str
    sector: Sector | None
    quantity: float  # shares held, > 0 (fund v1 holds longs)
    close: float  # the close it is marked at, > 0 (a frozen name: its last close)


@dataclass(frozen=True)
class Book:
    """The fund as it stands before the trade."""

    cash: float
    holdings: tuple[Holding, ...]
    peak_nav: float  # highest NAV since inception (the drawdown brake's reference)
    traded_today: float = 0.0  # gross value of orders already set for this session's close


@dataclass(frozen=True)
class ProposedTrade:
    ticker: str
    sector: Sector | None  # the name's Glint sector; None if unknown
    direction: Direction
    size: float  # target weight, fraction of NAV before the trade


@dataclass(frozen=True)
class Quote:
    """Reference price data for the traded name."""

    close: float | None  # the latest close
    close_date: date | None
    adv: float | None  # 3-month average daily dollar volume (`average_daily_dollar_volume`)


@dataclass(frozen=True)
class Prices:
    session: date  # the latest completed session, from the caller's clock
    calendar: tuple[date, ...]  # trading sessions up to and including `session`
    quotes: Mapping[str, Quote] = field(default_factory=dict[str, Quote])


def average_daily_dollar_volume(bars: Sequence[tuple[float, float]]) -> float | None:
    """Mean of close × volume over the last `ADV_WINDOW_SESSIONS` (close, volume) bars, oldest
    first. None when there are fewer bars than that, or a bar without a positive close."""
    if len(bars) < ADV_WINDOW_SESSIONS:
        return None
    window = bars[-ADV_WINDOW_SESSIONS:]
    if any(not (c > 0) or not (v >= 0) for c, v in window):
        return None
    return sum(c * v for c, v in window) / ADV_WINDOW_SESSIONS


def sessions_old(calendar: Sequence[date], close_date: date, session: date) -> int | None:
    """Sessions in the calendar after `close_date`, up to and including `session`. None unless
    both are sessions in the calendar and the close isn't after the session: a calendar that
    doesn't reach back to the close can't say how old it is."""
    if session not in calendar or close_date not in calendar or close_date > session:
        return None
    return sum(1 for d in calendar if close_date < d <= session)


# --- The trade ----------------------------------------------------------------------------------


@dataclass(frozen=True)
class _State:
    """Everything the limits read, before and after a trade to `target`."""

    nav: float
    price: float
    held: float  # shares of the traded name held now
    q: float  # shares traded (+ buy, − sell)
    cash_after: float
    nav_after: float
    name_before: float
    name_after: float
    sector_before: float | None
    sector_after: float | None
    cash_before: float
    order_value: float


def order_quantity(book: Book, ticker: str, close: float, size: float) -> float:
    """Shares to trade (+ buy, − sell) to make `ticker` `size` of NAV, at `close`."""
    return _shares(size, _nav(book, ticker, close), _held(book, ticker), close)


def _shares(target: float, nav: float, held: float, price: float) -> float:
    """Shares that move the name to `target` of `nav`. An order worth less than `NO_ORDER` of
    NAV is float noise from converting the current weight back to shares: it is no order.
    A long target never sells more shares than are held."""
    delta = target * nav - held * price
    if abs(delta) <= NO_ORDER * nav:
        return 0.0
    if target == 0:
        return -held  # an exit sells exactly what is held: float division could sell more
    q = delta / price
    return max(q, -held) if target > 0 else q  # a long target never sells past zero


def _held(book: Book, ticker: str) -> float:
    return sum(h.quantity for h in book.holdings if h.ticker == ticker)


def _nav(book: Book, ticker: str, close: float) -> float:
    """NAV, with the traded name marked at the reference close."""
    return book.cash + sum(
        h.quantity * (close if h.ticker == ticker else h.close) for h in book.holdings
    )


def _state(
    book: Book, trade: ProposedTrade, price: float, limits: MandateLimits, target: float
) -> _State:
    nav = _nav(book, trade.ticker, price)
    held = _held(book, trade.ticker)
    q = _shares(target, nav, held, price)
    s = limits.slippage_bps / 10_000
    if q > 0:
        cash_after = book.cash - q * price * (1 + s) - limits.commission_per_order
    elif q < 0:
        cash_after = book.cash - q * price * (1 - s) - limits.commission_per_order
    else:
        cash_after = book.cash
    others = sum(h.quantity * h.close for h in book.holdings if h.ticker != trade.ticker)
    name_value_after = (held + q) * price
    nav_after = cash_after + others + name_value_after
    sector_others: float | None = None
    if trade.sector is not None and all(h.sector is not None for h in book.holdings):
        sector_others = sum(
            h.quantity * h.close
            for h in book.holdings
            if h.ticker != trade.ticker and h.sector == trade.sector
        )
    return _State(
        nav=nav,
        price=price,
        held=held,
        q=q,
        cash_after=cash_after,
        nav_after=nav_after,
        name_before=held * price / nav,
        name_after=name_value_after / nav_after,
        sector_before=None if sector_others is None else (sector_others + held * price) / nav,
        sector_after=None
        if sector_others is None
        else (sector_others + name_value_after) / nav_after,
        cash_before=book.cash / nav,
        order_value=abs(q) * price,
    )


# --- Formatting ---------------------------------------------------------------------------------


def _trim(x: float, places: int) -> str:
    text = f"{x:.{places}f}"
    return text.rstrip("0").rstrip(".") if "." in text else text


def _pct(x: float, places: int = 1) -> str:
    return f"{x * 100:.{places}f}%"


def _limit_pct(x: float) -> str:
    return _trim(x * 100, 4) + "%"


def _pct_against(value: float, threshold: float, worse: Callable[[float, float], bool]) -> str:
    """`value` as a percentage with enough places that a breach never reads as equal to (or on
    the right side of) the limit, and a pass never reads as a breach."""
    breach = worse(value, threshold)
    limit = round(threshold * 100, 10)
    for places in range(1, 7):
        if worse(round(value * 100, places), limit) == breach:
            return _pct(value, places)
    return _pct(value, 6)


def _over(a: float, b: float) -> bool:
    return a > b


def _at_or_over(a: float, b: float) -> bool:
    return a >= b


def _under(a: float, b: float) -> bool:
    return a < b


def _missing(message: str, code: NoteCode = NoteCode.MISSING_INPUT) -> CellNote:
    return CellNote(code=code, message=message)


# --- The limits ---------------------------------------------------------------------------------


@dataclass(frozen=True)
class _Ctx:
    book: Book
    trade: ProposedTrade
    prices: Prices
    limits: MandateLimits
    quote: Quote | None
    drawdown: float | None


def _single_name(c: _Ctx, st: _State | None) -> LimitResult:
    lim, t = c.limits.single_name_max, c.trade.ticker
    if st is None:
        return _no_price(LimitId.SINGLE_NAME, lim, f"{t}'s weight can't be measured")
    if st.nav_after <= 0:
        return _no_nav(LimitId.SINGLE_NAME, lim)
    v = st.name_after
    shown = _pct_against(v, lim, _over)
    if v <= lim:
        return LimitResult(
            limit=LimitId.SINGLE_NAME,
            value=v,
            threshold=lim,
            passed=True,
            sentence=f"{t} would be {shown} against a {_limit_pct(lim)} limit.",
        )
    if v < st.name_before:
        return LimitResult(
            limit=LimitId.SINGLE_NAME,
            value=v,
            threshold=lim,
            passed=True,
            sentence=(
                f"{t} would be {shown} against a {_limit_pct(lim)} limit: allowed, because the "
                f"trade brings it down from {_pct(st.name_before)}."
            ),
        )
    return LimitResult(
        limit=LimitId.SINGLE_NAME,
        value=v,
        threshold=lim,
        passed=False,
        sentence=f"{t} would be {shown} against a {_limit_pct(lim)} limit.",
    )


def _sector(c: _Ctx, st: _State | None) -> LimitResult:
    lim = c.limits.sector_max
    if st is None:
        return _no_price(LimitId.SECTOR, lim, "the sector's weight can't be measured")
    unknown = [h.ticker for h in c.book.holdings if h.sector is None]
    if c.trade.sector is None:
        unknown.insert(0, c.trade.ticker)
    if st.sector_after is None or st.sector_before is None:
        names = ", ".join(unknown)
        if st.q < 0:  # selling lowers the name's sector, whichever it is
            return LimitResult(
                limit=LimitId.SECTOR,
                value=None,
                threshold=lim,
                passed=True,
                sentence=f"Selling {c.trade.ticker} can only lower its sector's weight.",
                note=_missing(f"No Glint sector for {names}"),
            )
        return LimitResult(
            limit=LimitId.SECTOR,
            value=None,
            threshold=lim,
            passed=False,
            sentence=f"Sector exposure can't be measured: no Glint sector for {names}.",
            note=_missing(f"No Glint sector for {names}"),
        )
    if st.nav_after <= 0:
        return _no_nav(LimitId.SECTOR, lim)
    sector = c.trade.sector
    assert sector is not None
    v = st.sector_after
    shown = _pct_against(v, lim, _over)
    base = f"{sector.value} would be {shown} against a {_limit_pct(lim)} limit."
    if v <= lim:
        return LimitResult(limit=LimitId.SECTOR, value=v, threshold=lim, passed=True, sentence=base)
    if v < st.sector_before:
        return LimitResult(
            limit=LimitId.SECTOR,
            value=v,
            threshold=lim,
            passed=True,
            sentence=base[:-1]
            + f": allowed, because the trade brings it down from {_pct(st.sector_before)}.",
        )
    return LimitResult(limit=LimitId.SECTOR, value=v, threshold=lim, passed=False, sentence=base)


def _cash_floor(c: _Ctx, st: _State | None) -> LimitResult:
    floor = c.limits.cash_floor
    if st is None:
        return _no_price(LimitId.CASH_FLOOR, floor, "cash after the trade can't be measured")
    if st.nav_after <= 0 or st.cash_after < 0:
        return LimitResult(
            limit=LimitId.CASH_FLOOR,
            value=None,
            threshold=floor,
            passed=False,
            sentence=(
                f"Cash would be negative ({st.cash_after:,.2f}) after the trade's cost: "
                "the fund can't pay for it."
            ),
            note=CellNote(
                code=NoteCode.NEGATIVE_DENOMINATOR, message="Cash or NAV below zero after the trade"
            ),
        )
    v = st.cash_after / st.nav_after
    shown = _pct_against(v, floor, _under)
    base = f"Cash would be {shown} against a {_limit_pct(floor)} floor."
    if v >= floor:
        return LimitResult(
            limit=LimitId.CASH_FLOOR, value=v, threshold=floor, passed=True, sentence=base
        )
    if v > st.cash_before:
        return LimitResult(
            limit=LimitId.CASH_FLOOR,
            value=v,
            threshold=floor,
            passed=True,
            sentence=base[:-1]
            + f": allowed, because the trade raises it from {_pct(st.cash_before)}.",
        )
    return LimitResult(
        limit=LimitId.CASH_FLOOR, value=v, threshold=floor, passed=False, sentence=base
    )


def _order_vs_adv(c: _Ctx, st: _State | None) -> LimitResult:
    lim, t = c.limits.order_max_adv_fraction, c.trade.ticker
    if st is None:
        return _no_price(LimitId.ORDER_VS_ADV, lim, "the order's value can't be measured")
    if st.q == 0:
        return LimitResult(
            limit=LimitId.ORDER_VS_ADV,
            value=0.0,
            threshold=lim,
            passed=True,
            sentence="No order: the position is already at this size.",
        )
    adv = c.quote.adv if c.quote is not None else None
    if adv is None or not (adv > 0):
        message = f"No 3-month average daily dollar volume for {t}"
        return LimitResult(
            limit=LimitId.ORDER_VS_ADV,
            value=None,
            threshold=lim,
            passed=False,
            sentence=f"{message} ({ADV_WINDOW_SESSIONS} sessions needed): no order can be sized.",
            note=_missing(message, NoteCode.INSUFFICIENT_HISTORY),
        )
    v = st.order_value / adv
    return LimitResult(
        limit=LimitId.ORDER_VS_ADV,
        value=v,
        threshold=lim,
        passed=v <= lim,
        sentence=(
            f"The order would be {_pct_against(v, lim, _over)} of {t}'s 3-month average daily "
            f"dollar volume against a {_limit_pct(lim)} limit."
        ),
    )


def _daily_turnover(c: _Ctx, st: _State | None) -> LimitResult:
    lim = c.limits.daily_turnover_max
    if st is None:
        return _no_price(LimitId.DAILY_TURNOVER, lim, "the order's value can't be measured")
    v = (c.book.traded_today + st.order_value) / st.nav
    return LimitResult(
        limit=LimitId.DAILY_TURNOVER,
        value=v,
        threshold=lim,
        passed=v <= lim,
        sentence=(
            f"Trading this session would be {_pct_against(v, lim, _over)} of NAV against a "
            f"{_limit_pct(lim)} limit."
        ),
    )


def _no_shorts(c: _Ctx) -> LimitResult:
    signed = (c.trade.size if c.trade.direction is Direction.LONG else -c.trade.size) + 0.0
    short = c.trade.direction is Direction.SHORT or signed < 0
    # Fund v1 holds longs and cash (D5): `allow_shorts` is refused by the mandate's validation,
    # and a short fails here whatever the mandate says.
    if short:
        return LimitResult(
            limit=LimitId.NO_SHORTS,
            value=signed,
            threshold=0.0,
            passed=False,
            sentence=f"Fund v1 holds longs and cash only: this would open a short in "
            f"{c.trade.ticker}.",
        )
    return LimitResult(
        limit=LimitId.NO_SHORTS,
        value=signed,
        threshold=0.0,
        passed=True,
        sentence="The trade opens no short position.",
    )


def _stale_price(c: _Ctx) -> LimitResult:
    lim, t = c.limits.stale_price_max_sessions, c.trade.ticker
    threshold = None if lim is None else float(lim)
    if lim is None:
        return LimitResult(
            limit=LimitId.STALE_PRICE,
            value=None,
            threshold=None,
            passed=False,
            sentence="The stale-price limit is not set in this mandate: no trading.",
            note=_missing("stale_price_max_sessions is null"),
        )
    q = c.quote
    if q is None or q.close is None or q.close_date is None or not (q.close > 0):
        return LimitResult(
            limit=LimitId.STALE_PRICE,
            value=None,
            threshold=threshold,
            passed=False,
            sentence=f"No close for {t}: no trading without a price.",
            note=_missing(f"No close for {t}"),
        )
    age = sessions_old(c.prices.calendar, q.close_date, c.prices.session)
    if age is None:
        return LimitResult(
            limit=LimitId.STALE_PRICE,
            value=None,
            threshold=threshold,
            passed=False,
            sentence=(
                f"{t}'s close of {q.close_date.isoformat()} can't be placed against the session "
                f"of {c.prices.session.isoformat()}: no trading."
            ),
            note=_missing("Session not in the calendar, or close after it", NoteCode.STALE_DATA),
        )
    unit = "session" if age == 1 else "sessions"
    return LimitResult(
        limit=LimitId.STALE_PRICE,
        value=float(age),
        threshold=threshold,
        passed=age <= lim,
        sentence=(
            f"{t}'s last close ({q.close_date.isoformat()}) is {age} {unit} old against a "
            f"{lim}-session limit."
        ),
    )


def _drawdown(c: _Ctx, st: _State | None) -> LimitResult:
    brake = c.limits.drawdown_brake
    dd = c.drawdown
    if dd is None:
        return _no_price(LimitId.DRAWDOWN_BRAKE, brake, "NAV can't be measured")
    shown = _pct_against(abs(dd), abs(brake), _at_or_over)
    below = "The fund is at its peak" if dd == 0 else f"The fund is {shown} below its peak"
    on = dd <= brake
    buying = st is not None and st.q > 0
    if not on:
        return LimitResult(
            limit=LimitId.DRAWDOWN_BRAKE,
            value=dd,
            threshold=brake,
            passed=True,
            sentence=f"{below}; the drawdown brake is at {_limit_pct(-brake)}.",
        )
    if buying:
        return LimitResult(
            limit=LimitId.DRAWDOWN_BRAKE,
            value=dd,
            threshold=brake,
            passed=False,
            sentence=f"{below}, past the {_limit_pct(-brake)} drawdown brake: no new buying.",
        )
    return LimitResult(
        limit=LimitId.DRAWDOWN_BRAKE,
        value=dd,
        threshold=brake,
        passed=True,
        sentence=f"{below}, past the {_limit_pct(-brake)} drawdown brake; selling is allowed.",
    )


def _no_nav(limit: LimitId, threshold: float) -> LimitResult:
    return LimitResult(
        limit=limit,
        value=None,
        threshold=threshold,
        passed=False,
        sentence="The trade's cost would leave the fund with no NAV, so no weight can be measured.",
        note=CellNote(
            code=NoteCode.NEGATIVE_DENOMINATOR, message="NAV at or below zero after the trade"
        ),
    )


def _no_price(limit: LimitId, threshold: float, what: str) -> LimitResult:
    return LimitResult(
        limit=limit,
        value=None,
        threshold=threshold,
        passed=False,
        sentence=f"No usable close for the name, so {what}.",
        note=_missing("No reference close for the traded name"),
    )


# --- check --------------------------------------------------------------------------------------


def _validate(book: Book, trade: ProposedTrade) -> None:
    if not math.isfinite(trade.size):
        raise LimitInputError(f"size must be a finite number, got {trade.size!r}")
    if not (math.isfinite(book.cash) and book.cash >= 0):
        raise LimitInputError(f"cash must be finite and not negative, got {book.cash!r}")
    if not (math.isfinite(book.traded_today) and book.traded_today >= 0):
        raise LimitInputError(f"traded_today must be ≥ 0, got {book.traded_today!r}")
    if not (math.isfinite(book.peak_nav) and book.peak_nav >= 0):
        raise LimitInputError(f"peak_nav must be ≥ 0, got {book.peak_nav!r}")
    seen: set[str] = set()
    for h in book.holdings:
        if h.ticker in seen:
            raise LimitInputError(f"{h.ticker} appears twice in the book")
        seen.add(h.ticker)
        if not (math.isfinite(h.quantity) and h.quantity > 0):
            raise LimitInputError(f"{h.ticker}: quantity must be > 0 in a long-only book")
        if not (math.isfinite(h.close) and h.close > 0):
            raise LimitInputError(f"{h.ticker}: close must be > 0")
        if h.ticker == trade.ticker and h.sector != trade.sector:
            raise LimitInputError(
                f"{trade.ticker}: the proposal says {trade.sector}, the book says {h.sector}"
            )


def _results(c: _Ctx, st: _State | None) -> list[LimitResult]:
    return [
        _single_name(c, st),
        _sector(c, st),
        _cash_floor(c, st),
        _order_vs_adv(c, st),
        _daily_turnover(c, st),
        _no_shorts(c),
        _stale_price(c),
        _drawdown(c, st),
    ]


_GROWING_WITH_BUYS = frozenset(
    {
        LimitId.SINGLE_NAME,
        LimitId.SECTOR,
        LimitId.CASH_FLOOR,
        LimitId.ORDER_VS_ADV,
        LimitId.DAILY_TURNOVER,
    }
)
_GROWING_WITH_SELLS = frozenset({LimitId.ORDER_VS_ADV, LimitId.DAILY_TURNOVER})


def check(
    book: Book,
    proposal: ProposedTrade,
    prices: Prices,
    mandate: Mandate,
    stage: LimitStage,
) -> LimitCheck:
    """Every limit at the proposed size, and the largest size that passes them all."""
    _validate(book, proposal)
    limits = mandate.limits
    quote = prices.quotes.get(proposal.ticker)
    price = quote.close if quote is not None and quote.close is not None else None
    if price is not None and not (math.isfinite(price) and price > 0):
        price = None

    if price is not None:
        nav = _nav(book, proposal.ticker, price)
    else:
        nav = book.cash + sum(h.quantity * h.close for h in book.holdings)
    if not (nav > 0):
        raise LimitInputError(f"NAV must be > 0, got {nav!r}")
    peak = max(book.peak_nav, nav)
    drawdown = nav / peak - 1
    held_value = sum(
        h.quantity * (price if price is not None else h.close)
        for h in book.holdings
        if h.ticker == proposal.ticker
    )
    current = held_value / nav
    ctx = _Ctx(book, proposal, prices, limits, quote, drawdown)

    def evaluate(target: float) -> list[LimitResult]:
        st = None if price is None else _state(book, proposal, price, limits, target)
        return _results(ctx, st)

    results = evaluate(proposal.size if proposal.direction is Direction.LONG else -proposal.size)
    passed = all(r.passed for r in results)
    max_size = _largest_passing(ctx, evaluate, current)
    return LimitCheck(
        stage=stage,
        mandate_version=mandate.version,
        results=results,
        passed=passed,
        max_size=max_size,
    )


def _largest_passing(
    c: _Ctx, evaluate: Callable[[float], list[LimitResult]], current: float
) -> float:
    trade = c.trade
    if trade.direction is Direction.SHORT or trade.size == current:
        return current
    up = trade.size > current
    end = 1.0 if up else 0.0
    if (up and end <= current) or (not up and end >= current):
        return current
    growing = _GROWING_WITH_BUYS if up else _GROWING_WITH_SELLS

    def all_pass(target: float) -> bool:
        return all(r.passed for r in evaluate(target))

    def growing_pass(target: float) -> bool:
        return all(r.passed for r in evaluate(target) if r.limit in growing)

    if growing_pass(end):
        best = end
    else:
        ok, bad = current, end  # growing limits pass at `ok` (no trade) and fail at `bad`
        for _ in range(_BISECTION_STEPS):
            mid = (ok + bad) / 2
            if mid in (ok, bad):
                break
            if growing_pass(mid):
                ok = mid
            else:
                bad = mid
        best = ok
        if up:
            best = math.floor(best / SIZE_STEP) * SIZE_STEP
            if best > ok:  # float division can land a grid step past the boundary
                best -= SIZE_STEP
        else:
            best = math.ceil(best / SIZE_STEP) * SIZE_STEP
            if best < ok:
                best += SIZE_STEP
        if (up and best <= current) or (not up and best >= current):
            return current
    if not all_pass(best):
        return current
    return best


def inputs_record(book: Book, proposal: ProposedTrade, prices: Prices) -> dict[str, object]:
    """What `check` read, as JSON-ready data for the `limit_checks` row (replayable)."""
    return {
        "book": {
            "cash": book.cash,
            "peak_nav": book.peak_nav,
            "traded_today": book.traded_today,
            "holdings": [
                {**asdict(h), "sector": h.sector.value if h.sector else None} for h in book.holdings
            ],
        },
        "proposal": {
            "ticker": proposal.ticker,
            "sector": proposal.sector.value if proposal.sector else None,
            "direction": proposal.direction.value,
            "size": proposal.size,
        },
        "prices": {
            "session": prices.session.isoformat(),
            "calendar": [d.isoformat() for d in prices.calendar],
            "quotes": {
                t: {
                    "close": q.close,
                    "close_date": q.close_date.isoformat() if q.close_date else None,
                    "adv": q.adv,
                }
                for t, q in sorted(prices.quotes.items())
            },
        },
    }
