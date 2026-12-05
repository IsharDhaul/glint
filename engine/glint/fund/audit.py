"""Run every invariant (`glint.fund.invariants`) on every session a fund has processed.

The audit re-derives cash and positions from scratch, from the ledger's fills and split
adjustments, and reads every close straight from the build. It shares no state with the code
that wrote the snapshots, so a bug in the session loop shows up here as a violation.

The tables that hold numbers (`funds`, `fills`, `nav_snapshots`) aren't hashed, so the audit also
compares each row to the hashed event that recorded it (principle 12): an edited row is a
violation even though the chain verifies. And it re-derives holdings a second way, as the sum of
fills scaled by every split the build knows since each fill, so a split the session loop missed
shows up too.
"""

import sqlite3
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date

from glint.contracts.enums import LedgerEventType, OrderSide
from glint.fund import book as books
from glint.fund import invariants as inv
from glint.fund import ledger, store
from glint.fund.ledger import ChainCheck
from glint.fund.prices import PriceBook


@dataclass(frozen=True)
class AuditResult:
    sessions: int
    fills: int
    chain: ChainCheck
    violations: list[inv.Violation] = field(default_factory=list[inv.Violation])

    @property
    def ok(self) -> bool:
        return not self.violations


def audit(con: sqlite3.Connection, owner_id: str, fund_id: str, prices: PriceBook) -> AuditResult:
    fund = store.get(con, owner_id, fund_id)
    chain = ledger.verify_fund(con, owner_id, fund_id)
    found: list[inv.Violation] = list(inv.chain_verifies(chain))
    found += _fund_row(con, owner_id, fund_id, fund)

    fill_rows = {f.id: f for f in books.fills(con, owner_id, fund_id)}
    found += _fill_rows(con, owner_id, fund_id, fill_rows)
    calendar = set(prices.calendar)
    for f in fill_rows.values():
        found += inv.fill_at_close(
            inv.FillFacts(f.id, f.ticker, f.side, f.price, f.slippage_bps, f.session),
            prices.close(f.ticker, f.session),
            calendar,
        )

    found += _nav_rows(con, owner_id, fund_id)
    moves = ledger.events(
        con, owner_id, fund_id, types=(LedgerEventType.FILL, LedgerEventType.SPLIT_ADJUSTMENT)
    )
    snaps = con.execute(
        "SELECT session, cash, positions_value, nav FROM nav_snapshots"
        " WHERE owner_id = ? AND fund_id = ? ORDER BY session",
        (owner_id, fund_id),
    ).fetchall()
    b = books.BookState(fund.starting_capital)
    i = 0
    for row in snaps:
        session = date.fromisoformat(row["session"])
        try:
            while i < len(moves) and (moved := moves[i].session) is not None and moved <= session:
                b = books.fold_one(b, moves[i], fill_rows)
                i += 1
        except books.BookError as exc:  # e.g. a sale of more than the ledger says is held
            found.append(inv.Violation("ledger_folds", session, str(exc)))
            found += _holdings_from_fills(b, fill_rows.values(), prices, session)
            break
        closes: dict[str, float | None] = {}
        for t in b.positions:
            m = prices.mark(t, session)
            closes[t] = None if m is None else m.close
        facts = inv.SessionFacts(
            session=session,
            stored_cash=float(row["cash"]),
            stored_positions_value=float(row["positions_value"]),
            stored_nav=float(row["nav"]),
            cash=b.cash,
            holdings={t: p.quantity for t, p in b.positions.items()},
            closes=closes,
        )
        found += inv.nav_identity(facts)
        found += inv.cash_never_negative(facts)
        found += _holdings_from_fills(b, fill_rows.values(), prices, session)
        if not prices.is_session(session):
            found.append(inv.Violation("nav_identity", session, "snapshot on a non-session"))
    return AuditResult(sessions=len(snaps), fills=len(fill_rows), chain=chain, violations=found)


def _differs(a: object, b: object) -> bool:
    if isinstance(a, int | float) and isinstance(b, int | float):
        return abs(float(a) - float(b)) > 1e-9 * max(1.0, abs(float(a)))
    return str(a) != str(b)


def _fund_row(
    con: sqlite3.Connection, owner_id: str, fund_id: str, fund: store.FundRecord
) -> list[inv.Violation]:
    capital, inception = store.row_values(con, owner_id, fund_id)
    if _differs(capital, fund.starting_capital) or inception != fund.inception:
        return [
            inv.Violation(
                "rows_match_events",
                None,
                f"the funds row says {capital:,.2f} from {inception}; FUND_INIT says"
                f" {fund.starting_capital:,.2f} from {fund.inception}",
            )
        ]
    return []


def _fill_rows(
    con: sqlite3.Connection,
    owner_id: str,
    fund_id: str,
    fill_rows: dict[str, books.FillRecord],
) -> list[inv.Violation]:
    """Each fill row equals its FILL event, and fills after the session its order was placed."""
    found: list[inv.Violation] = []
    placed = {
        e.ref_id: e.session
        for e in ledger.events(con, owner_id, fund_id, types=(LedgerEventType.ORDER,))
    }
    for e in ledger.events(con, owner_id, fund_id, types=(LedgerEventType.FILL,)):
        f = fill_rows.get(e.ref_id or "")
        if f is None:
            found.append(inv.Violation("rows_match_events", e.session, f"no row for {e.ref_id}"))
            continue
        row: dict[str, object] = {
            "order_id": f.order_id,
            "ticker": f.ticker,
            "side": f.side.value,
            "quantity": f.quantity,
            "price": f.price,
            "slippage_bps": f.slippage_bps,
            "commission": f.commission,
        }
        wrong = sorted(k for k, v in row.items() if _differs(v, e.payload.get(k)))
        if wrong or f.session != e.session:
            found.append(
                inv.Violation(
                    "rows_match_events",
                    e.session,
                    f"fill {f.id} ({f.ticker}) differs from its event: {wrong or ['session']}",
                )
            )
        at = placed.get(f.order_id)
        if at is None or not f.session > at:
            found.append(
                inv.Violation(
                    "fill_at_close",
                    f.session,
                    f"fill {f.id} ({f.ticker}) is not after its order's session ({at})",
                )
            )
    return found


def _nav_rows(con: sqlite3.Connection, owner_id: str, fund_id: str) -> list[inv.Violation]:
    found: list[inv.Violation] = []
    rows: dict[str, sqlite3.Row] = {
        r["id"]: r
        for r in con.execute(
            "SELECT id, session, cash, positions_value, nav, spy_close, drawdown"
            " FROM nav_snapshots WHERE owner_id = ? AND fund_id = ?",
            (owner_id, fund_id),
        ).fetchall()
    }
    for e in ledger.events(con, owner_id, fund_id, types=(LedgerEventType.NAV,)):
        r = rows.pop(e.ref_id or "", None)
        if r is None:
            found.append(inv.Violation("rows_match_events", e.session, f"no row for {e.ref_id}"))
            continue
        pairs: dict[str, tuple[object, object]] = {
            "cash": (r["cash"], e.payload.get("cash")),
            "positions_value": (r["positions_value"], e.payload.get("positions_value")),
            "nav": (r["nav"], e.payload.get("nav")),
            "spy_close": (r["spy_close"], e.payload.get("benchmark_close")),
            "drawdown": (r["drawdown"], e.payload.get("drawdown")),
        }
        wrong = sorted(k for k, (a, b) in pairs.items() if _differs(a, b))
        if wrong or e.session is None or r["session"] != e.session.isoformat():
            found.append(
                inv.Violation(
                    "rows_match_events",
                    e.session,
                    f"NAV snapshot differs from its event: {wrong or ['session']}",
                )
            )
    found += [
        inv.Violation(
            "rows_match_events", date.fromisoformat(r["session"]), "a NAV snapshot with no event"
        )
        for r in rows.values()
    ]
    return found


def _holdings_from_fills(
    b: books.BookState,
    fills: Iterable[books.FillRecord],
    prices: PriceBook,
    session: date,
) -> list[inv.Violation]:
    """Holdings = Σ signed fill quantity × the build's split ratio since the fill."""
    expected: dict[str, float] = {}
    for f in fills:
        if f.session > session:
            continue
        sign = 1.0 if f.side is OrderSide.BUY else -1.0
        q = sign * f.quantity * prices.split_ratio(f.ticker, f.session, session)
        expected[f.ticker] = expected.get(f.ticker, 0.0) + q
    found: list[inv.Violation] = []
    for t in sorted(set(expected) | set(b.positions)):
        want, have = expected.get(t, 0.0), b.quantity(t)
        if abs(want - have) > books.QUANTITY_EPSILON * max(1.0, abs(want)):
            found.append(
                inv.Violation(
                    "holdings_match_splits",
                    session,
                    f"{t}: the ledger holds {have:g} shares; fills and the build's splits give"
                    f" {want:g}",
                )
            )
    return found
