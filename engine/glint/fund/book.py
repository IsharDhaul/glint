"""Cash and positions, derived from fills and split adjustments (WT-26 step 3).

Nothing here is stored and edited: the book at any session is a fold over the ledger's FILL and
SPLIT_ADJUSTMENT events in sequence order, reading each fill's quantity, price and commission
from its `fills` row. Starting capital comes from the fund's FUND_INIT.

- A buy pays `quantity × price + commission`; a sell receives `quantity × price − commission`.
  The price already carries slippage (close × (1 ± slippage)).
- **Cost basis** is the total paid for the shares held, slippage and commission included. A sell
  removes cost in proportion to the shares sold (average cost).
- A split multiplies the quantity by `split_to / split_from` and leaves the cost unchanged, so
  value and cost per position don't move with a split.
"""

import sqlite3
from dataclasses import dataclass, field, replace
from datetime import date

from glint.contracts.enums import LedgerEventType, OrderSide
from glint.contracts.fund import LedgerEvent
from glint.core.errors import GlintError
from glint.fund import ledger

QUANTITY_EPSILON = 1e-9
"""Shares. A position this close to zero after a sell is closed (float noise after a split)."""


class BookError(GlintError):
    code = "BOOK"


@dataclass(frozen=True)
class PositionState:
    quantity: float
    cost: float  # total paid for the shares held


@dataclass(frozen=True)
class FillRecord:
    id: str
    order_id: str
    ticker: str
    side: OrderSide
    quantity: float
    price: float
    slippage_bps: float
    commission: float
    session: date
    build_id: str


@dataclass(frozen=True)
class BookState:
    cash: float
    positions: dict[str, PositionState] = field(default_factory=dict[str, PositionState])

    def quantity(self, ticker: str) -> float:
        p = self.positions.get(ticker)
        return p.quantity if p else 0.0

    def apply_fill(self, f: FillRecord) -> "BookState":
        pos = dict(self.positions)
        held = pos.get(f.ticker, PositionState(0.0, 0.0))
        if f.side is OrderSide.BUY:
            cash = self.cash - (f.quantity * f.price + f.commission)
            pos[f.ticker] = PositionState(
                held.quantity + f.quantity, held.cost + f.quantity * f.price + f.commission
            )
        else:
            if f.quantity > held.quantity + QUANTITY_EPSILON:
                raise BookError(f"fill {f.id} sells {f.quantity} {f.ticker}, {held.quantity} held")
            cash = self.cash + (f.quantity * f.price - f.commission)
            left = held.quantity - f.quantity
            if left <= QUANTITY_EPSILON:
                pos.pop(f.ticker, None)
            else:
                pos[f.ticker] = PositionState(left, held.cost * left / held.quantity)
        return BookState(cash, pos)

    def apply_split(self, ticker: str, ratio: float) -> "BookState":
        held = self.positions.get(ticker)
        if held is None:
            return self
        pos = dict(self.positions)
        pos[ticker] = replace(held, quantity=held.quantity * ratio)
        return BookState(self.cash, pos)


def _fill(row: sqlite3.Row) -> FillRecord:
    return FillRecord(
        id=row["id"],
        order_id=row["order_id"],
        ticker=row["ticker"],
        side=OrderSide(row["side"]),
        quantity=float(row["quantity"]),
        price=float(row["price"]),
        slippage_bps=float(row["slippage_bps"]),
        commission=float(row["commission"]),
        session=date.fromisoformat(row["session"]),
        build_id=row["build_id"],
    )


def fills(
    con: sqlite3.Connection, owner_id: str, fund_id: str, since: date | None = None
) -> list[FillRecord]:
    rows = con.execute(
        "SELECT f.* FROM fills f JOIN ledger_events e ON e.ref_kind = 'fill' AND e.ref_id = f.id"
        " AND e.fund_id = f.fund_id AND e.owner_id = f.owner_id"
        " WHERE f.owner_id = ? AND f.fund_id = ? AND f.session >= ? ORDER BY e.seq",
        (owner_id, fund_id, (since or date.min).isoformat()),
    ).fetchall()
    return [_fill(r) for r in rows]


def fold_one(book: BookState, e: LedgerEvent, fill_rows: dict[str, FillRecord]) -> BookState:
    """The book after one more ledger event (only fills and splits move it)."""
    if e.event_type is LedgerEventType.FILL:
        if e.ref_id is None or e.ref_id not in fill_rows:
            raise BookError(f"ledger seq {e.seq} names fill {e.ref_id}, which has no row")
        return book.apply_fill(fill_rows[e.ref_id])
    if e.event_type is LedgerEventType.SPLIT_ADJUSTMENT:
        return book.apply_split(str(e.payload["ticker"]), float(e.payload["ratio"]))
    return book


def fold(capital: float, events: list[LedgerEvent], fill_rows: dict[str, FillRecord]) -> BookState:
    """The book after `events`, from the starting capital."""
    book = BookState(capital)
    for e in events:
        book = fold_one(book, e, fill_rows)
    return book


def book_at(
    con: sqlite3.Connection,
    owner_id: str,
    fund_id: str,
    capital: float,
    through: date | None = None,
) -> BookState:
    """The book after every fill and split up to and including session `through` (all if None)."""
    evs = ledger.events(
        con,
        owner_id,
        fund_id,
        types=(LedgerEventType.FILL, LedgerEventType.SPLIT_ADJUSTMENT),
    )
    if through is not None:
        evs = [e for e in evs if e.session is not None and e.session <= through]
    rows = {f.id: f for f in fills(con, owner_id, fund_id)}
    return fold(capital, evs, rows)
