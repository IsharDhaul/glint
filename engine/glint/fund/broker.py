"""The paper broker (WT-26 step 2). Paper only (principle 14): it writes rows, nothing else.

**Submit.** An order placed after session P's close fills at the next session's close. In replay
the calendar names that session; live, the next session isn't in the build yet, so the order
expects the next weekday and fills at the first real session on or after it. An order is
rejected at once, with a reason in an ORDER_REJECTED event, when the name has no price in the
build, has stopped trading (its last close is older than P), would sell more than the fund holds
(fund v1 holds longs only, D5), or is less than one share.

**Quantities** are whole shares, rounded down, so an order never costs more than it was sized
at. The exception is selling a whole position, which sells exactly what is held: after a split
that can be a fraction of a share. No cash in lieu: an issuer pays it at a price the build
doesn't have, so the fraction stays held until a sale of the whole position sells it.

**Fill.** At the fill session's close: price = close × (1 + slippage) for a buy, × (1 − slippage)
for a sell, slippage and commission from the fund's current mandate. Sells fill before buys in a
session, so a sale's proceeds can pay for a purchase at the same close. A buy whose cost is above
the cash on hand at that close is rejected (cash never goes negative); so is an order whose name
has no close that session. A split between placing and filling scales the order by its ratio,
and a buy or a partial sale is rounded down to whole shares on the new basis; if that leaves less
than one share, the order is refused with a reason (never a zero-quantity fill).

The broker checks no mandate limits: the limit checker (WT-22) runs at proposal and at decision
time, before an order reaches the broker (principle 11).
"""

import math
import sqlite3
from dataclasses import dataclass
from datetime import date

from glint.contracts.api import CellNote
from glint.contracts.enums import LedgerEventType, NoteCode, OrderSide
from glint.contracts.fund import Fill, OrderAck, OrderRequest, Position
from glint.contracts.protocols import Clock
from glint.fund import book as books
from glint.fund import ledger, store
from glint.fund import mandate as mandates
from glint.fund.ledger import WALL, Recorder
from glint.fund.prices import PriceBook

WHOLE_SHARE_EPSILON = 1e-9
"""A quantity within this of a whole number is that number (float noise from a division)."""


@dataclass(frozen=True)
class PendingOrder:
    id: str
    ticker: str
    side: OrderSide
    quantity: float
    placed: date  # the session whose close it was placed after
    fill_session: date  # expected; fills at the first session on or after it
    seq: int  # its ORDER event


def _whole(q: float) -> float:
    return float(math.floor(q + WHOLE_SHARE_EPSILON))


def pending_orders(con: sqlite3.Connection, owner_id: str, fund_id: str) -> list[PendingOrder]:
    """Orders with neither a fill nor a rejection, in the order they were placed."""
    rows = con.execute(
        """
        SELECT o.id, o.ticker, o.side, o.quantity, o.session, e.seq, e.session AS placed
        FROM orders o
        JOIN ledger_events e ON e.owner_id = o.owner_id AND e.fund_id = o.fund_id
             AND e.event_type = 'order' AND e.ref_kind = 'order' AND e.ref_id = o.id
        WHERE o.owner_id = ? AND o.fund_id = ?
          AND NOT EXISTS (SELECT 1 FROM fills f WHERE f.order_id = o.id)
          AND NOT EXISTS (SELECT 1 FROM ledger_events r
                          WHERE r.owner_id = o.owner_id AND r.fund_id = o.fund_id
                            AND r.event_type = 'order_rejected'
                            AND r.ref_kind = 'order' AND r.ref_id = o.id)
        ORDER BY e.seq
        """,
        (owner_id, fund_id),
    ).fetchall()
    return [
        PendingOrder(
            id=r["id"],
            ticker=r["ticker"],
            side=OrderSide(r["side"]),
            quantity=float(r["quantity"]),
            placed=date.fromisoformat(r["placed"]),
            fill_session=date.fromisoformat(r["session"]),
            seq=int(r["seq"]),
        )
        for r in rows
    ]


class PaperBroker:
    """Implements `glint.contracts.protocols.Broker` against `user.sqlite` and one build."""

    name = "paper"

    def __init__(
        self,
        con: sqlite3.Connection,
        owner_id: str,
        prices: PriceBook,
        clock: Clock,
        rec: Recorder = WALL,
    ) -> None:
        self.con = con
        self.owner_id = owner_id
        self.prices = prices
        self.clock = clock
        self.rec = rec

    # --- Broker protocol ---------------------------------------------------------------------

    def submit(self, order: OrderRequest) -> OrderAck:
        fund = store.get(self.con, self.owner_id, order.fund_id)
        placed = self.clock.session()
        # Never a close that happened before the order: with a stale build (live, the build ends
        # Friday and it's Wednesday) the next session is after today, not after the build's end.
        fill_session = self.prices.next_session(max(placed, self.clock.now().date()))
        ticker = order.ticker.strip().upper()
        with ledger.transaction(self.con):
            reason, quantity = self._refusal(fund, ticker, order, placed)
            if reason is not None:
                return self._reject_request(
                    fund.id, ticker, order, placed=placed, fill_session=fill_session, reason=reason
                )
            order_id = self.rec.new_id()
            self.con.execute(
                "INSERT INTO orders (id, owner_id, fund_id, decision_id, ticker, side, quantity,"
                " session, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    order_id,
                    self.owner_id,
                    fund.id,
                    order.decision_id,
                    ticker,
                    order.side.value,
                    quantity,
                    fill_session.isoformat(),
                    self.rec.now(),
                ),
            )
            ledger.append(
                self.con,
                self.owner_id,
                fund.id,
                LedgerEventType.ORDER,
                {
                    "ticker": ticker,
                    "side": order.side.value,
                    "quantity": quantity,
                    "requested_quantity": order.quantity,
                    "placed_after_close_of": placed.isoformat(),
                    "fills_at_close_of": fill_session.isoformat(),
                    "decision_id": order.decision_id,
                    "broker": self.name,
                },
                session=placed,
                ref_kind="order",
                ref_id=order_id,
                rec=self.rec,
            )
        return OrderAck(order_id=order_id, session=fill_session, accepted=True, reason=None)

    def positions(self, fund_id: str) -> list[Position]:
        fund = store.get(self.con, self.owner_id, fund_id)
        session = self.clock.session()
        b = books.book_at(self.con, self.owner_id, fund_id, fund.starting_capital, session)
        return positions_view(b, self.prices, session)

    def fills(self, fund_id: str, since: date | None = None) -> list[Fill]:
        return [
            Fill(
                order_id=f.order_id,
                ticker=f.ticker,
                side=f.side,
                quantity=f.quantity,
                price=f.price,
                session=f.session,
            )
            for f in books.fills(self.con, self.owner_id, fund_id, since)
        ]

    # --- Settlement (called by the fund engine for each session) ------------------------------

    def settle(self, fund_id: str, session: date) -> list[books.FillRecord]:
        """Fill or reject every pending order due at `session`'s close. Sells first."""
        fund = store.get(self.con, self.owner_id, fund_id)
        limits = mandates.current_mandate(self.con, self.owner_id, fund_id).limits
        due = [
            o for o in pending_orders(self.con, self.owner_id, fund_id) if o.fill_session <= session
        ]
        due.sort(key=lambda o: (o.side is OrderSide.BUY, o.seq))
        b = books.book_at(self.con, self.owner_id, fund_id, fund.starting_capital, session)
        done: list[books.FillRecord] = []
        s = limits.slippage_bps / 10_000
        for o in due:
            ratio = self.prices.split_ratio(o.ticker, o.placed, session)
            quantity = o.quantity * ratio
            if ratio != 1.0 and o.side is OrderSide.BUY:
                quantity = _whole(quantity)  # whole shares on the new basis, rounded down
                if quantity < 1:
                    self._reject_order(
                        fund_id,
                        o,
                        session,
                        f"after the {o.ticker} split the order is less than one whole share",
                    )
                    continue
            close = self.prices.close(o.ticker, session)
            if close is None:
                self._reject_order(
                    fund_id,
                    o,
                    session,
                    f"{o.ticker} has no close on {session}: it did not trade that session",
                )
                continue
            if o.side is OrderSide.BUY:
                price = close * (1 + s)
                cost = quantity * price + limits.commission_per_order
                if cost > b.cash:
                    self._reject_order(
                        fund_id,
                        o,
                        session,
                        f"not enough cash at the {session} close: the buy costs {cost:,.2f},"
                        f" cash is {b.cash:,.2f}",
                    )
                    continue
            else:
                price = close * (1 - s)
                held = b.quantity(o.ticker)
                if quantity > held + books.QUANTITY_EPSILON:
                    self._reject_order(
                        fund_id,
                        o,
                        session,
                        f"sells {quantity:g} {o.ticker} but the fund holds {held:g}"
                        " (fund v1 holds longs only)",
                    )
                    continue
                if quantity >= held - books.QUANTITY_EPSILON:
                    quantity = held  # the whole position, fraction included
                elif ratio != 1.0:
                    quantity = _whole(quantity)  # whole shares on the new basis, rounded down
                    if quantity < 1:
                        self._reject_order(
                            fund_id,
                            o,
                            session,
                            f"after the {o.ticker} split the sale is less than one whole share"
                            f" and not the whole position ({held:g} held); no cash in lieu",
                        )
                        continue
                if b.cash + quantity * price - limits.commission_per_order < 0:
                    self._reject_order(
                        fund_id,
                        o,
                        session,
                        f"the sale's proceeds ({quantity * price:,.2f}) don't cover the"
                        f" {limits.commission_per_order:,.2f} commission and cash would go"
                        " below zero",
                    )
                    continue
            record = books.FillRecord(
                id=self.rec.new_id(),
                order_id=o.id,
                ticker=o.ticker,
                side=o.side,
                quantity=quantity,
                price=price,
                slippage_bps=limits.slippage_bps,
                commission=limits.commission_per_order,
                session=session,
                build_id=self.prices.build_id,
            )
            b = b.apply_fill(record)
            self.con.execute(
                "INSERT INTO fills (id, owner_id, order_id, fund_id, ticker, side, quantity, price,"
                " slippage_bps, commission, session, build_id, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    record.id,
                    self.owner_id,
                    o.id,
                    fund_id,
                    o.ticker,
                    o.side.value,
                    quantity,
                    price,
                    limits.slippage_bps,
                    limits.commission_per_order,
                    session.isoformat(),
                    self.prices.build_id,
                    self.rec.now(),
                ),
            )
            ledger.append(
                self.con,
                self.owner_id,
                fund_id,
                LedgerEventType.FILL,
                {
                    "order_id": o.id,
                    "ticker": o.ticker,
                    "side": o.side.value,
                    "quantity": quantity,
                    "close": close,
                    "price": price,
                    "slippage_bps": limits.slippage_bps,
                    "commission": limits.commission_per_order,
                    "split_ratio_since_order": ratio,
                    "cash_after": b.cash,
                    "build_id": self.prices.build_id,
                },
                session=session,
                ref_kind="fill",
                ref_id=record.id,
                rec=self.rec,
            )
            done.append(record)
        return done

    # --- helpers -------------------------------------------------------------------------------

    def _refusal(
        self, fund: store.FundRecord, ticker: str, order: OrderRequest, placed: date
    ) -> tuple[str | None, float]:
        if not self.prices.has_bars(ticker):
            return f"no price: {ticker} has no bars in build {self.prices.build_id}", 0.0
        mark = self.prices.mark(ticker, placed)
        if mark is None:
            return f"no price: {ticker} has no close on or before {placed}", 0.0
        if mark.frozen:
            return (
                f"{ticker} has stopped trading: its last close is {mark.close_date},"
                f" before {placed}",
                0.0,
            )
        if order.side is OrderSide.BUY:
            q = _whole(order.quantity)
            if q < 1:
                return f"less than one whole share ({order.quantity:g})", 0.0
            return None, q
        b = books.book_at(self.con, self.owner_id, fund.id, fund.starting_capital, placed)
        already = sum(  # on today's share basis: a split since a sale was placed scales it
            o.quantity * self.prices.split_ratio(ticker, o.placed, placed)
            for o in pending_orders(self.con, self.owner_id, fund.id)
            if o.ticker == ticker and o.side is OrderSide.SELL
        )
        held = b.quantity(ticker) - already
        if order.quantity > held + books.QUANTITY_EPSILON:
            return (
                f"sells {order.quantity:g} {ticker} but the fund holds {max(held, 0.0):g}"
                " not already being sold (fund v1 holds longs only)",
                0.0,
            )
        if order.quantity >= held - books.QUANTITY_EPSILON:
            return None, held  # the whole position, fraction included
        q = _whole(order.quantity)
        if q < 1:
            return f"less than one whole share ({order.quantity:g})", 0.0
        return None, q

    def _reject_request(
        self,
        fund_id: str,
        ticker: str,
        order: OrderRequest,
        *,
        placed: date,
        fill_session: date,
        reason: str,
    ) -> OrderAck:
        request_id = self.rec.new_id()
        ledger.append(
            self.con,
            self.owner_id,
            fund_id,
            LedgerEventType.ORDER_REJECTED,
            {
                "stage": "submit",
                "ticker": ticker,
                "side": order.side.value,
                "requested_quantity": order.quantity,
                "decision_id": order.decision_id,
                "reason": reason,
            },
            session=placed,
            ref_kind="order_request",
            ref_id=request_id,
            rec=self.rec,
        )
        return OrderAck(order_id=request_id, session=fill_session, accepted=False, reason=reason)

    def _reject_order(self, fund_id: str, o: PendingOrder, session: date, reason: str) -> None:
        ledger.append(
            self.con,
            self.owner_id,
            fund_id,
            LedgerEventType.ORDER_REJECTED,
            {
                "stage": "fill",
                "ticker": o.ticker,
                "side": o.side.value,
                "quantity": o.quantity,
                "reason": reason,
            },
            session=session,
            ref_kind="order",
            ref_id=o.id,
            rec=self.rec,
        )


def positions_view(b: books.BookState, prices: PriceBook, session: date) -> list[Position]:
    """Contract positions at `session`: marked at the close, or the last close if frozen."""
    marks = {t: prices.mark(t, session) for t in b.positions}
    nav = b.cash + sum(p.quantity * m.close for t, p in b.positions.items() if (m := marks[t]))
    out: list[Position] = []
    for t in sorted(b.positions):
        p = b.positions[t]
        m = marks[t]
        ref = prices.company(t)
        notes: dict[str, CellNote] = {}
        if m is None:
            notes["close"] = CellNote(
                code=NoteCode.MISSING_INPUT, message=f"{t} has no close in the build"
            )
        elif m.frozen:
            notes["close"] = CellNote(
                code=NoteCode.STALE_DATA,
                message=f"{t} stopped trading: held at its last close, {m.close_date}",
            )
        value = None if m is None else p.quantity * m.close
        out.append(
            Position(
                ticker=t,
                cik=ref.cik or "",
                sector=ref.sector,
                quantity=p.quantity,
                cost_basis=p.cost,
                close=None if m is None else m.close,
                close_date=None if m is None else m.close_date,
                value=value,
                weight=None if value is None or nav <= 0 else value / nav,
                frozen=bool(m and m.frozen),
                notes=notes,
            )
        )
    return out
