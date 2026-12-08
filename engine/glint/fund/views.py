"""Read-only views of the fund in contract shapes, shared by the API, the CLI and the mocks.

Every figure here is read from rows the session loop wrote, or derived from the ledger; nothing
is computed in the browser (WT-34) and nothing is written.
"""

import sqlite3
from datetime import date

from glint.contracts.api import CellNote
from glint.contracts.enums import NoteCode
from glint.contracts.fund import FundSummary, NavPoint, Position
from glint.fund import book as books
from glint.fund import risk, store
from glint.fund.broker import positions_view
from glint.fund.prices import PriceBook


def nav_points(
    con: sqlite3.Connection, owner_id: str, fund_id: str, since: date | None = None
) -> list[NavPoint]:
    rows = con.execute(
        "SELECT session, nav, cash, positions_value, spy_close, drawdown FROM nav_snapshots"
        " WHERE owner_id = ? AND fund_id = ? AND session >= ? ORDER BY session",
        (owner_id, fund_id, (since or date.min).isoformat()),
    ).fetchall()
    out: list[NavPoint] = []
    for r in rows:
        notes: dict[str, CellNote] = {}
        if r["spy_close"] is None:
            notes["spy_close"] = CellNote(
                code=NoteCode.MISSING_INPUT, message="The benchmark has no close this session"
            )
        out.append(
            NavPoint(
                session=date.fromisoformat(r["session"]),
                nav=float(r["nav"]),
                cash=float(r["cash"]),
                positions_value=float(r["positions_value"]),
                spy_close=None if r["spy_close"] is None else float(r["spy_close"]),
                drawdown=float(r["drawdown"]),
                notes=notes,
            )
        )
    return out


RISK_FIELDS = ("cash_weight", "volatility", "beta", "max_drawdown", "returns_used")
"""Summary fields from `risk.report` (contract 2026-12-08)."""


def summary(con: sqlite3.Connection, owner_id: str, f: store.FundRecord) -> FundSummary:
    pts = nav_points(con, owner_id, f.id)
    if not pts:
        why = CellNote(
            code=NoteCode.INSUFFICIENT_HISTORY,
            message="No session processed yet: run `glint fund replay`",
        )
        return FundSummary(
            session=None,
            nav=None,
            cash=None,
            drawdown=None,
            return_since_inception=None,
            spy_return_since_inception=None,
            notes=dict.fromkeys(
                (
                    "session",
                    "nav",
                    "cash",
                    "drawdown",
                    "return_since_inception",
                    "spy_return_since_inception",
                    *RISK_FIELDS,
                ),
                why,
            ),
        )
    first, last = pts[0], pts[-1]
    notes: dict[str, CellNote] = {}
    spy_ret: float | None = None
    if first.spy_close and last.spy_close:
        spy_ret = last.spy_close / first.spy_close - 1
    else:
        notes["spy_return_since_inception"] = CellNote(
            code=NoteCode.MISSING_INPUT,
            message="SPY has no close at inception or at the latest session",
        )
    # The fund-level figures only: exposure by name needs prices, and isn't part of the summary.
    rr = risk.report(pts, [], last.cash)
    notes.update({k: n for k, n in rr.notes.items() if k in RISK_FIELDS})
    return FundSummary(
        session=last.session,
        nav=last.nav,
        cash=last.cash,
        drawdown=last.drawdown,
        return_since_inception=last.nav / f.starting_capital - 1,
        spy_return_since_inception=spy_ret,
        cash_weight=rr.cash_weight,
        volatility=rr.volatility,
        beta=rr.beta,
        max_drawdown=rr.max_drawdown,
        returns_used=rr.returns_used,
        notes=notes,
    )


def positions(
    con: sqlite3.Connection, owner_id: str, f: store.FundRecord, prices: PriceBook
) -> tuple[date | None, list[Position], float]:
    """Positions and cash at the latest processed session."""
    pts = nav_points(con, owner_id, f.id)
    if not pts:
        return None, [], f.starting_capital
    session = pts[-1].session
    b = books.book_at(con, owner_id, f.id, f.starting_capital, session)
    return session, positions_view(b, prices, session), b.cash
