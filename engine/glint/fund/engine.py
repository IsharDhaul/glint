"""The fund's session loop (WT-26 steps 2–7): what happens at each session, in order.

For every session after the last one processed, up to the clock's session:

1. **Mandate.** Any mandate version created since the last session is written to the ledger.
2. **Splits** (at the open). Each held name with a split that session gets a SPLIT_ADJUSTMENT:
   quantity × ratio, cost unchanged.
3. **Fills** (at the close). The broker fills or rejects every order due (`broker.settle`).
4. **Frozen names.** A held name with no close that session is marked at its last close and
   flagged once with TICKER_FROZEN.
5. **NAV.** One `nav_snapshots` row and a NAV event: cash + Σ quantity × close, SPY's close
   alongside, drawdown from the highest NAV so far. Price return only (D18).
6. **Drawdown brake.** The session NAV first falls to the brake (−15% from the peak in the
   default mandate), a MODE_CHANGE event puts the fund in human mode (D8).
7. **Outcome reviews** due that session (`glint.fund.reviews`).

Each session is one transaction: it lands whole or not at all, so a crash never leaves half a
session in the ledger. A session is processed once (`nav_snapshots` is unique per session).
"""

import sqlite3
from dataclasses import dataclass, field
from datetime import date

from glint.contracts.enums import FundMode, LedgerEventType
from glint.core.errors import GlintError
from glint.fund import book as books
from glint.fund import ledger, reviews, store
from glint.fund import mandate as mandates
from glint.fund.broker import PaperBroker
from glint.fund.clock import ReplayClock
from glint.fund.ledger import WALL, Recorder
from glint.fund.prices import PriceBook


class EngineError(GlintError):
    code = "FUND_ENGINE"


@dataclass(frozen=True)
class SessionResult:
    session: date
    cash: float
    positions_value: float
    nav: float
    spy_close: float | None
    drawdown: float
    fills: int
    rejections: int
    events: list[LedgerEventType] = field(default_factory=list[LedgerEventType])


def last_processed(con: sqlite3.Connection, owner_id: str, fund_id: str) -> date | None:
    row = con.execute(
        "SELECT max(session) FROM nav_snapshots WHERE owner_id = ? AND fund_id = ?",
        (owner_id, fund_id),
    ).fetchone()
    return date.fromisoformat(row[0]) if row and row[0] else None


def _peak(con: sqlite3.Connection, owner_id: str, fund_id: str) -> float | None:
    """The highest NAV so far."""
    row = con.execute(
        "SELECT max(nav) FROM nav_snapshots WHERE owner_id = ? AND fund_id = ?",
        (owner_id, fund_id),
    ).fetchone()
    return None if row is None or row[0] is None else float(row[0])


def open_fund(
    con: sqlite3.Connection,
    owner_id: str,
    prices: PriceBook,
    *,
    capital: float | None,
    name: str,
    rec: Recorder = WALL,
) -> store.FundRecord:
    """Start the fund at the build's last session and process that session, all or nothing:
    a failure leaves no fund without its inception NAV."""
    with ledger.transaction(con):
        f = store.start(con, owner_id, inception=prices.latest, capital=capital, name=name, rec=rec)
        advance(con, owner_id, f.id, prices, prices.latest, rec=rec)
    return f


def advance(
    con: sqlite3.Connection,
    owner_id: str,
    fund_id: str,
    prices: PriceBook,
    through: date,
    *,
    rec: Recorder = WALL,
) -> list[SessionResult]:
    """Process every session after the last processed one, up to and including `through`, with
    a replay clock standing at each session in turn."""
    fund = store.get(con, owner_id, fund_id)
    last = last_processed(con, owner_id, fund_id)
    todo = [s for s in prices.sessions(last, through) if s >= fund.inception]
    if last is None and fund.inception not in todo and todo:
        raise EngineError(f"inception {fund.inception} is not a session in build {prices.build_id}")
    out: list[SessionResult] = []
    for session in todo:
        clock = ReplayClock(prices.calendar, session)
        with ledger.transaction(con):
            out.append(process_session(con, owner_id, fund, prices, clock, rec=rec))
    return out


def process_session(
    con: sqlite3.Connection,
    owner_id: str,
    fund: store.FundRecord,
    prices: PriceBook,
    clock: ReplayClock,
    *,
    rec: Recorder = WALL,
) -> SessionResult:
    session = clock.session()
    seq0 = _top_seq(con, owner_id, fund.id)

    # 1. mandate versions not yet in the ledger
    ledgered = {
        int(e.payload["version"])
        for e in ledger.events(con, owner_id, fund.id, types=(LedgerEventType.MANDATE_VERSION,))
    }
    for m in mandates.mandate_history(con, owner_id, fund.id):
        if m.version not in ledgered:
            ledger.append(
                con,
                owner_id,
                fund.id,
                LedgerEventType.MANDATE_VERSION,
                {"version": m.version, "limits": m.limits.model_dump(mode="json")},
                session=session,
                ref_kind="mandate",
                ref_id=str(m.version),
                rec=rec,
            )
    limits = mandates.current_mandate(con, owner_id, fund.id).limits

    # 2. splits at the open: every split since the last processed session's close
    prev_session = last_processed(con, owner_id, fund.id)
    b = books.book_at(con, owner_id, fund.id, fund.starting_capital)
    for ticker in sorted(b.positions):
        for sp in prices.splits_between(ticker, prev_session, session):
            before = b.quantity(ticker)
            b = b.apply_split(ticker, sp.ratio)
            ledger.append(
                con,
                owner_id,
                fund.id,
                LedgerEventType.SPLIT_ADJUSTMENT,
                {
                    "ticker": ticker,
                    "split_from": sp.split_from,
                    "split_to": sp.split_to,
                    "ratio": sp.ratio,
                    "quantity_before": before,
                    "quantity_after": b.quantity(ticker),
                    "execution_date": sp.execution_date.isoformat(),
                    "cost_unchanged": True,
                },
                session=session,
                ref_kind="split",
                ref_id=f"{ticker}:{sp.execution_date.isoformat()}",
                rec=rec,
            )

    # 3. fills at the close
    broker = PaperBroker(con, owner_id, prices, clock, rec)
    filled = broker.settle(fund.id, session)
    b = books.book_at(con, owner_id, fund.id, fund.starting_capital)

    # 4. frozen names
    flagged = {
        (str(e.payload["ticker"]), str(e.payload["last_close_date"]))
        for e in ledger.events(con, owner_id, fund.id, types=(LedgerEventType.TICKER_FROZEN,))
    }
    positions_value = 0.0
    for ticker in sorted(b.positions):
        mark = prices.mark(ticker, session)
        if mark is None:
            raise EngineError(f"{ticker} is held but has no close on or before {session}")
        positions_value += b.positions[ticker].quantity * mark.close
        if mark.frozen and (ticker, mark.close_date.isoformat()) not in flagged:
            ledger.append(
                con,
                owner_id,
                fund.id,
                LedgerEventType.TICKER_FROZEN,
                {
                    "ticker": ticker,
                    "last_close": mark.close,
                    "last_close_date": mark.close_date.isoformat(),
                    "quantity": b.positions[ticker].quantity,
                    "message": f"{ticker} has no close on {session}: held at its last close"
                    f" ({mark.close_date}) and flagged",
                },
                session=session,
                ref_kind="ticker",
                ref_id=ticker,
                rec=rec,
            )

    # 5. NAV
    nav = b.cash + positions_value
    peak = _peak(con, owner_id, fund.id)
    prev_nav = ledger.events(con, owner_id, fund.id, types=(LedgerEventType.NAV,), tail=1)
    was_engaged = bool(prev_nav and prev_nav[-1].payload.get("brake_engaged"))
    peak = nav if peak is None else max(peak, nav)
    drawdown = nav / peak - 1 if peak > 0 else 0.0
    engaged = drawdown <= limits.drawdown_brake
    spy_close = prices.close(prices.benchmark, session)
    snap_id = rec.new_id()
    con.execute(
        "INSERT INTO nav_snapshots (id, owner_id, fund_id, session, cash, positions_value, nav,"
        " spy_close, drawdown, build_id, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            snap_id,
            owner_id,
            fund.id,
            session.isoformat(),
            b.cash,
            positions_value,
            nav,
            spy_close,
            drawdown,
            prices.build_id,
            rec.now(),
        ),
    )
    ledger.append(
        con,
        owner_id,
        fund.id,
        LedgerEventType.NAV,
        {
            "cash": b.cash,
            "positions_value": positions_value,
            "nav": nav,
            "peak_nav": peak,
            "drawdown": drawdown,
            "benchmark": prices.benchmark,
            "benchmark_close": spy_close,
            "price_return_only": True,
            "build_id": prices.build_id,
            "brake": limits.drawdown_brake,
            "brake_engaged": engaged,
        },
        session=session,
        ref_kind="nav_snapshot",
        ref_id=snap_id,
        rec=rec,
    )

    # 6. drawdown brake: the first session it is engaged, each time, under the brake in force
    # that session (a new mandate version that tightens the brake past today's drawdown fires it)
    if engaged and not was_engaged:
        ledger.append(
            con,
            owner_id,
            fund.id,
            LedgerEventType.MODE_CHANGE,
            {
                "from": store.mode(con, owner_id, fund.id).value,
                "to": FundMode.HUMAN.value,
                "reason": "drawdown_brake",
                "drawdown": drawdown,
                "brake": limits.drawdown_brake,
                "message": f"NAV is {drawdown:.1%} from its peak, at or past the"
                f" {limits.drawdown_brake:.0%} brake: the fund is in human mode",
            },
            session=session,
            ref_kind="fund",
            ref_id=fund.id,
            rec=rec,
        )

    # 7. outcome reviews
    reviews.run(con, owner_id, fund.id, prices, session, rec=rec)

    new = [e for e in ledger.events(con, owner_id, fund.id) if e.seq > seq0]
    return SessionResult(
        session=session,
        cash=b.cash,
        positions_value=positions_value,
        nav=nav,
        spy_close=spy_close,
        drawdown=drawdown,
        fills=len(filled),
        rejections=sum(1 for e in new if e.event_type is LedgerEventType.ORDER_REJECTED),
        events=[e.event_type for e in new],
    )


def _top_seq(con: sqlite3.Connection, owner_id: str, fund_id: str) -> int:
    row = con.execute(
        "SELECT max(seq) FROM ledger_events WHERE owner_id = ? AND fund_id = ?",
        (owner_id, fund_id),
    ).fetchone()
    return int(row[0] or 0)
