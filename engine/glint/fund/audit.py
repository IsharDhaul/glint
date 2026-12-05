"""Run every invariant (`glint.fund.invariants`) on every session a fund has processed.

The audit re-derives cash and positions from scratch, from the ledger's fills and split
adjustments, and reads every close straight from the build. It shares no state with the code
that wrote the snapshots, so a bug in the session loop shows up here as a violation.
"""

import sqlite3
from dataclasses import dataclass, field
from datetime import date

from glint.contracts.enums import LedgerEventType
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

    fill_rows = {f.id: f for f in books.fills(con, owner_id, fund_id)}
    calendar = set(prices.calendar)
    for f in fill_rows.values():
        found += inv.fill_at_close(
            inv.FillFacts(f.id, f.ticker, f.side, f.price, f.slippage_bps, f.session),
            prices.close(f.ticker, f.session),
            calendar,
        )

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
        while i < len(moves) and (moved := moves[i].session) is not None and moved <= session:
            b = books.fold_one(b, moves[i], fill_rows)
            i += 1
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
        if not prices.is_session(session):
            found.append(inv.Violation("nav_identity", session, "snapshot on a non-session"))
    return AuditResult(sessions=len(snaps), fills=len(fill_rows), chain=chain, violations=found)
