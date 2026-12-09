"""Shadow books (WT-63 step 2): what the fund's own screens would have done, on read.

A shadow book starts at the fund's inception with the fund's starting capital and moves forward
one session at a time, on the fund's rules. It is never a backtest: it covers only the sessions
the fund has lived through (PLAN.md §9.2), and nothing it computes is stored (N1).

**Which screen runs.** A book follows the saved-screen runs stored in `user.sqlite`, as stored
(N2: a screen is never re-run on a past build). A run is usable at a session only when it is
dated on or before it: its `run_at` date (UTC) ≤ the session. `usable_runs` is the one place
that rule lives. At each session a book reads, per saved screen, the newest usable run; a
session with no new run carries the last one forward.

**Each session, in the fund's order** (`glint.fund.engine.process_session`, the paper broker):

1. Splits at the open: held shares × the split ratio.
2. Orders placed after the previous close fill at this close (D6): sells first, then buys, at
   close × (1 ± slippage) plus the mandate's commission per order. A split since the order
   scales it (a buy to whole shares on the new basis); a name with no close that session, a buy
   costing more than the cash, or a sale of more than is held is rejected, as the broker does.
3. Mark: cash + each holding at its close (a name that stopped trading at its last close).
4. Decide after the close; the orders fill at the next session's close.

**Placing an order** follows the broker's submit rules: a name with no close that session
(it has stopped trading, or has no bars) can't be traded; quantities are whole shares, rounded
down; less than one share is no order; selling a whole position sells exactly what is held,
fraction included.

**Equal-weight screen.** Every name in the usable runs (all saved screens; each ticker once),
in equal weight: (1 − the mandate's cash floor) ÷ the number of names, in whole shares at this
close. It trades at the first session a run is usable, then at the first session on or after
`rebalance_day` of each month. Names it can't price that session are left as they are.

**Screen-only rules.** From the usable runs that kept their rank order (USER_SCHEMA_VERSION 3);
a name's rank is its best rank across those runs. Each session: a holding leaves when it ranks
below `exit_rank` or drops out of the screens; a name ranked 1..`top_n` that isn't held enters
at (1 − cash floor) ÷ `top_n`. Every trade is sized through the mandate's limit checker
(`glint.fund.limits.check`, a pure function), turnover cap included, against a book that
already holds the orders placed earlier in the same session (as the agent room's book does,
`glint.agents.inputs.fund_state`), so two entries can't together cross a limit either would
pass alone. Exits are sized first,
then entries in rank order. An exit the limits cut sells what they allow and finishes on a later
session. An entry that the session's earlier trades leave less room for (the daily turnover
cap) waits for the next session, so it isn't bought at a sliver; an entry the limits cut for any
other reason is bought at the size they allow, and one they refuse is skipped.
"""

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime

from glint.contracts.enums import Direction, LimitStage, OrderSide
from glint.contracts.fund import Mandate
from glint.fund import limits
from glint.fund.book import QUANTITY_EPSILON
from glint.fund.prices import PriceBook

WHOLE_SHARE_EPSILON = 1e-9
"""As the paper broker: a quantity within this of a whole number is that number."""


@dataclass(frozen=True)
class RankedName:
    ticker: str
    cik: str | None
    rank: int  # 1 = best


@dataclass(frozen=True)
class ScreenRun:
    """One stored saved-screen run, as the scorecard reads it."""

    screen_id: str
    screen_name: str
    run_id: str
    build_id: str
    run_at: datetime
    tickers: tuple[str, ...]  # every passing ticker
    ranks: tuple[RankedName, ...] | None  # rank order; None: not stored or no rank block

    @property
    def at(self) -> datetime:
        """`run_at` in UTC (a stamp without a zone is read as UTC, as the app writes them)."""
        at = self.run_at if self.run_at.tzinfo is not None else self.run_at.replace(tzinfo=UTC)
        return at.astimezone(UTC)

    @property
    def run_date(self) -> date:
        """The run's date in UTC: the first session it may be used for."""
        return self.at.date()

    @property
    def ranked(self) -> bool:
        return self.ranks is not None


def usable_runs(runs: Sequence[ScreenRun], session: date) -> list[ScreenRun]:
    """Per saved screen, the newest run dated on or before `session`. A run dated after the
    session is never used for it (N2); ordered by screen name, then id."""
    latest: dict[str, ScreenRun] = {}
    for r in sorted(runs, key=lambda r: (r.at, r.run_id)):
        if r.run_date <= session:
            latest[r.screen_id] = r
    return sorted(latest.values(), key=lambda r: (r.screen_name, r.screen_id))


@dataclass(frozen=True)
class Order:
    ticker: str
    side: OrderSide
    quantity: float
    placed: date


@dataclass
class RunUse:
    run: ScreenRun
    first_session: date
    last_session: date
    sessions: int = 0


@dataclass
class ShadowResult:
    points: list[tuple[date, float, float]] = field(
        default_factory=list[tuple[date, float, float]]
    )  # (session, value, cash)
    cash: float = 0.0
    holdings: dict[str, float] = field(default_factory=dict[str, float])
    traded: float = 0.0  # gross value filled, slippage included
    first_fill: date | None = None
    uses: dict[str, RunUse] = field(default_factory=dict[str, RunUse])  # by run id
    sessions_without_run: int = 0  # sessions before any usable run
    sessions_unranked: int = 0  # screen rules: runs usable, none with ranks
    sessions_carried: int = 0  # sessions with a usable run and no run new that session
    ranks: dict[str, int] = field(default_factory=dict[str, int])  # latest best rank by ticker
    entry_ranks: dict[str, int] = field(default_factory=dict[str, int])  # rank when it entered
    pending: list[Order] = field(default_factory=list[Order])  # placed after the last session
    rejected: list[tuple[date, str, str]] = field(default_factory=list[tuple[date, str, str]])


@dataclass
class _State:
    cash: float
    qty: dict[str, float]
    peak: float
    value: float = 0.0


Decide = Callable[[date, "_State", list[ScreenRun], ShadowResult], list[Order]]


def _whole(q: float) -> float:
    return float(math.floor(q + WHOLE_SHARE_EPSILON))


def _settle(
    st: _State,
    orders: list[Order],
    session: date,
    *,
    prices: PriceBook,
    mandate: Mandate,
    out: ShadowResult,
) -> None:
    s = mandate.limits.slippage_bps / 10_000
    commission = mandate.limits.commission_per_order
    for o in sorted(orders, key=lambda o: o.side is OrderSide.BUY):  # stable: sells first
        ratio = prices.split_ratio(o.ticker, o.placed, session)
        q = o.quantity * ratio
        if ratio != 1.0 and o.side is OrderSide.BUY:
            q = _whole(q)
            if q < 1:
                out.rejected.append((session, o.ticker, "less than one share after a split"))
                continue
        close = prices.close(o.ticker, session)
        if close is None:
            out.rejected.append((session, o.ticker, f"no close on {session}"))
            continue
        if o.side is OrderSide.BUY:
            price = close * (1 + s)
            cost = q * price + commission
            if cost > st.cash:
                out.rejected.append((session, o.ticker, "not enough cash at the close"))
                continue
            st.cash -= cost
            st.qty[o.ticker] = st.qty.get(o.ticker, 0.0) + q
        else:
            price = close * (1 - s)
            held = st.qty.get(o.ticker, 0.0)
            if q > held + QUANTITY_EPSILON:
                out.rejected.append((session, o.ticker, "sells more than is held"))
                continue
            if q >= held - QUANTITY_EPSILON:
                q = held
            elif ratio != 1.0:
                q = _whole(q)
            if st.cash + q * price - commission < 0:
                out.rejected.append((session, o.ticker, "proceeds don't cover the commission"))
                continue
            st.cash += q * price - commission
            left = held - q
            if left <= QUANTITY_EPSILON:
                st.qty.pop(o.ticker, None)
            else:
                st.qty[o.ticker] = left
        out.traded += q * price
        if out.first_fill is None:
            out.first_fill = session


def _mark(st: _State, session: date, prices: PriceBook) -> float:
    value = st.cash
    for t, q in st.qty.items():
        m = prices.mark(t, session)
        if m is None:  # can't happen for a name the book bought at a close
            raise ValueError(f"{t} is held but has no close on or before {session}")
        value += q * m.close
    return value


def simulate(
    sessions: Sequence[date],
    capital: float,
    runs: Sequence[ScreenRun],
    prices: PriceBook,
    mandate: Mandate,
    *,
    decide: Decide,
    ranked_only: bool = False,
) -> ShadowResult:
    """Run a shadow book over `sessions` (inception first). `decide` places the orders after
    each close. `ranked_only`: the book reads only runs that kept their rank order."""
    out = ShadowResult()
    st = _State(cash=capital, qty={}, peak=capital)
    pending: list[Order] = []
    prev: date | None = None
    for session in sessions:
        if prev is not None:
            for t in list(st.qty):
                for sp in prices.splits_between(t, prev, session):
                    st.qty[t] *= sp.ratio
        _settle(st, pending, session, prices=prices, mandate=mandate, out=out)
        st.value = _mark(st, session, prices)
        st.peak = max(st.peak, st.value)
        out.points.append((session, st.value, st.cash))

        usable = usable_runs(runs, session)
        if not usable:
            out.sessions_without_run += 1
        if ranked_only:
            if usable and not any(r.ranked for r in usable):
                out.sessions_unranked += 1
            usable = [r for r in usable if r.ranked]
        if usable and all(r.run_id in out.uses for r in usable):
            out.sessions_carried += 1
        for r in usable:
            use = out.uses.get(r.run_id)
            if use is None:
                out.uses[r.run_id] = RunUse(r, session, session, 1)
            else:
                use.last_session, use.sessions = session, use.sessions + 1
        pending = decide(session, st, usable, out)
        prev = session
    out.cash, out.holdings, out.pending = st.cash, dict(st.qty), pending
    return out


# --- the two books ------------------------------------------------------------------------------


def _place(
    orders: list[Order],
    out: ShadowResult,
    session: date,
    prices: PriceBook,
    *,
    ticker: str,
    side: OrderSide,
    quantity: float,
    held: float,
) -> float:
    """Place an order as the broker's submit would take it; returns the quantity placed (0: no
    order). A refusal the broker would record is recorded in `out.rejected`."""
    if prices.close(ticker, session) is None:
        out.rejected.append((session, ticker, f"no close on {session}: it can't be traded"))
        return 0.0
    if side is OrderSide.SELL and quantity >= held - QUANTITY_EPSILON:
        q = held  # the whole position, fraction included
    else:
        q = _whole(quantity)
        if q < 1:
            return 0.0
    orders.append(Order(ticker, side, q, session))
    return q


def _rebalance_sessions(sessions: Sequence[date], prices: PriceBook, day: int) -> set[date]:
    """The first session on or after `day` of each month the sessions cover."""
    out: set[date] = set()
    months = sorted({(s.year, s.month) for s in sessions})
    for y, m in months:
        found = prices.first_session_on_or_after(date(y, m, day))
        if found is not None:
            out.add(found)
    return out


def equal_weight(
    sessions: Sequence[date], prices: PriceBook, cash_floor: float, rebalance_day: int
) -> Decide:
    rebalance = _rebalance_sessions(sessions, prices, rebalance_day)
    entered = False

    def decide(
        session: date, st: _State, usable: list[ScreenRun], out: ShadowResult
    ) -> list[Order]:
        nonlocal entered
        if not usable or (entered and session not in rebalance):
            return []
        entered = True
        names = sorted({t for r in usable for t in r.tickers})
        weight = (1 - cash_floor) / len(names)
        orders: list[Order] = []
        targets: dict[str, float] = {}
        for t in names:
            close = prices.close(t, session)
            if close is not None:
                targets[t] = _whole(weight * st.value / close)
        for t, held in sorted(st.qty.items()):
            if t not in names:
                _place(orders, out, session, prices, ticker=t, side=OrderSide.SELL,
                       quantity=held, held=held)  # fmt: skip
            elif t in targets and held - targets[t] > QUANTITY_EPSILON:
                _place(orders, out, session, prices, ticker=t, side=OrderSide.SELL,
                       quantity=held - targets[t], held=held)  # fmt: skip
        for t, target in targets.items():
            held = st.qty.get(t, 0.0)
            if target - held > QUANTITY_EPSILON:
                _place(orders, out, session, prices, ticker=t, side=OrderSide.BUY,
                       quantity=target - held, held=held)  # fmt: skip
        return orders

    return decide


def _limit_book(st: _State, session: date, prices: PriceBook, traded: float) -> limits.Book:
    holdings: list[limits.Holding] = []
    for t, q in sorted(st.qty.items()):
        m = prices.mark(t, session)
        assert m is not None
        holdings.append(limits.Holding(t, prices.company(t).sector, q, m.close))
    return limits.Book(
        cash=st.cash, holdings=tuple(holdings), peak_nav=st.peak, traded_today=traded
    )


@dataclass
class _Working:
    """The book as it will stand once this session's orders fill, at this session's closes.
    Each order placed is applied to it before the next is checked (principle 11: two entries
    can't together cross a limit either would pass alone)."""

    session: date
    prices: PriceBook
    mandate: Mandate
    book: _State
    traded: float = 0.0

    def check(
        self, ticker: str, target: float, *, fresh: bool = False
    ) -> tuple[float, float] | None:
        """(shares to trade, size) at the largest size the limits allow. `fresh`: as if
        nothing had traded yet this session. None: the name has no close today."""
        close = self.prices.close(ticker, self.session)
        if close is None:
            return None
        book = _limit_book(self.book, self.session, self.prices, 0.0 if fresh else self.traded)
        quote = limits.Quote(close, self.session, self.prices.adv(ticker, self.session))
        sector = self.prices.company(ticker).sector
        trade = limits.ProposedTrade(ticker, sector, Direction.LONG, target)
        # The checker measures how old the traded name's close is. The name has a close this
        # session, so this session is all the calendar it needs.
        px = limits.Prices(self.session, (self.session,), {ticker: quote})
        result = limits.check(book, trade, px, self.mandate, LimitStage.PROPOSAL)
        allowed = target if result.passed else result.max_size
        return limits.order_quantity(book, ticker, close, allowed), allowed

    def apply(self, ticker: str, side: OrderSide, q: float) -> None:
        """Count a placed order as filled at this session's close, as the agent room's book
        does for orders waiting to fill (`glint.agents.inputs.fund_state`)."""
        close = self.prices.close(ticker, self.session)
        assert close is not None
        slip = self.mandate.limits.slippage_bps / 10_000
        commission = self.mandate.limits.commission_per_order
        self.traded += q * close
        if side is OrderSide.BUY:
            self.book.cash -= q * close * (1 + slip) + commission
            self.book.qty[ticker] = self.book.qty.get(ticker, 0.0) + q
            return
        self.book.cash += q * close * (1 - slip) - commission
        left = self.book.qty[ticker] - q
        if left <= QUANTITY_EPSILON:
            self.book.qty.pop(ticker)
        else:
            self.book.qty[ticker] = left


def screen_rules(prices: PriceBook, mandate: Mandate, top_n: int, exit_rank: int) -> Decide:
    size = (1 - mandate.limits.cash_floor) / top_n

    def decide(
        session: date, st: _State, usable: list[ScreenRun], out: ShadowResult
    ) -> list[Order]:
        if not usable:
            return []
        best: dict[str, int] = {}
        passing: set[str] = set()
        for r in usable:
            passing.update(r.tickers)
            for n in r.ranks or ():
                best[n.ticker] = min(best.get(n.ticker, n.rank), n.rank)
        out.ranks = dict(best)
        copy = _State(cash=st.cash, qty=dict(st.qty), peak=st.peak, value=st.value)
        work = _Working(session, prices, mandate, copy)
        orders: list[Order] = []

        def place(ticker: str, side: OrderSide, quantity: float, held: float) -> float:
            q = _place(
                orders, out, session, prices, ticker=ticker, side=side, quantity=quantity, held=held
            )
            if q:
                work.apply(ticker, side, q)
            return q

        for t in sorted(st.qty):
            if t in passing and best.get(t, exit_rank + 1) <= exit_rank:
                continue  # still in the screens and inside the band: held
            found = work.check(t, 0.0)
            # no close today: `_place` records that it can't be traded, and it stays held
            place(t, OrderSide.SELL, st.qty[t] if found is None else -found[0], st.qty[t])
        for rank, t in sorted((r, t) for t, r in best.items() if r <= top_n and t not in st.qty):
            found = work.check(t, size)
            if found is None:
                continue
            q, allowed = found
            if allowed < size - limits.SIZE_STEP and work.traded > 0:
                fresh = work.check(t, size, fresh=True)
                if fresh is not None and fresh[1] > allowed + limits.SIZE_STEP:
                    continue  # today's earlier trades are what cut it: it enters another session
            if place(t, OrderSide.BUY, q, 0.0):
                out.entry_ranks[t] = rank
        return orders

    return decide
