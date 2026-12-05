"""Outcome reviews (WT-26 step 6): how each decision turned out at 30 and 90 days.

For every decision whose order filled, at each horizon in `config/agents.yaml`
(`review_horizons_days`, calendar days), the review runs at the first session on or after
fill session + horizon:

- **Return since the fill:** the name's close that session, put on the fill's share basis
  (× the split ratio since the fill), over the fill price (slippage included), minus one.
  Price return only (D18). A name that stopped trading is valued at its last close, and the
  review says so. For a sell, this is the return of the name since the fund sold it.
- **SPY over the same sessions:** SPY's close that session over its close on the fill session,
  minus one.
- **Exit triggers that fired** at any close from the session after the fill to the review.
  Code evaluates triggers written in this grammar; any other wording is listed as not evaluable,
  never guessed:

  | Trigger | Fires when |
  |---|---|
  | `stop_loss:-0.15` | return since the fill ≤ −15% |
  | `take_profit:0.25` | return since the fill ≥ +25% |
  | `lag_spy:-0.10` | return since the fill minus SPY's ≤ −10 percentage points |
"""

import re
import sqlite3
from dataclasses import dataclass
from datetime import date, timedelta

import orjson

from glint.contracts.config import load_agents
from glint.contracts.enums import LedgerEventType, OrderSide
from glint.fund import ledger
from glint.fund.ledger import WALL, Recorder
from glint.fund.prices import PriceBook

TRIGGER = re.compile(r"^\s*(stop_loss|take_profit|lag_spy)\s*:\s*([+-]?\d+(?:\.\d+)?)\s*$")


@dataclass(frozen=True)
class Trigger:
    kind: str
    threshold: float
    text: str


def parse_trigger(text: str) -> Trigger | None:
    m = TRIGGER.match(text)
    return None if m is None else Trigger(m.group(1), float(m.group(2)), text)


@dataclass(frozen=True)
class PathPoint:
    session: date
    ret: float
    spy_ret: float | None


def fired(trigger: Trigger, path: list[PathPoint]) -> bool:
    for p in path:
        if trigger.kind == "stop_loss" and p.ret <= trigger.threshold:
            return True
        if trigger.kind == "take_profit" and p.ret >= trigger.threshold:
            return True
        if (
            trigger.kind == "lag_spy"
            and p.spy_ret is not None
            and p.ret - p.spy_ret <= trigger.threshold
        ):
            return True
    return False


def evaluate(texts: list[str], path: list[PathPoint]) -> tuple[list[str], list[str]]:
    """(triggers that fired, triggers code can't evaluate)."""
    hit: list[str] = []
    unknown: list[str] = []
    for t in texts:
        parsed = parse_trigger(t)
        if parsed is None:
            unknown.append(t)
        elif fired(parsed, path):
            hit.append(t)
    return hit, unknown


@dataclass(frozen=True)
class ReviewSubject:
    decision_id: str
    exit_triggers: list[str]
    ticker: str
    side: OrderSide
    fill_price: float
    fill_session: date


def subjects(con: sqlite3.Connection, owner_id: str, fund_id: str) -> list[ReviewSubject]:
    """Each decision's first fill."""
    rows = con.execute(
        """
        SELECT d.id AS decision_id, d.exit_triggers_json, f.ticker, f.side, f.price, f.session
        FROM decisions d
        JOIN orders o ON o.decision_id = d.id AND o.owner_id = d.owner_id
        JOIN fills f ON f.order_id = o.id
        WHERE d.owner_id = ? AND o.fund_id = ?
        ORDER BY f.session, f.created_at, f.id
        """,
        (owner_id, fund_id),
    ).fetchall()
    seen: dict[str, ReviewSubject] = {}
    for r in rows:
        if r["decision_id"] in seen:
            continue
        seen[r["decision_id"]] = ReviewSubject(
            decision_id=r["decision_id"],
            exit_triggers=[str(x) for x in orjson.loads(r["exit_triggers_json"])],
            ticker=r["ticker"],
            side=OrderSide(r["side"]),
            fill_price=float(r["price"]),
            fill_session=date.fromisoformat(r["session"]),
        )
    return list(seen.values())


def _return_on(
    prices: PriceBook, s: ReviewSubject, session: date
) -> tuple[float, float, bool, float]:
    """(return since the fill, close used, frozen, split ratio)."""
    mark = prices.mark(s.ticker, session)
    if mark is None:
        raise ValueError(f"{s.ticker} has no close on or before {session}")
    ratio = prices.split_ratio(s.ticker, s.fill_session, session)
    return mark.close * ratio / s.fill_price - 1, mark.close, mark.frozen, ratio


def _spy_return(prices: PriceBook, start: date, end: date) -> float | None:
    a = prices.close(prices.benchmark, start)
    b = prices.close(prices.benchmark, end)
    return None if a is None or b is None else b / a - 1


def run(
    con: sqlite3.Connection,
    owner_id: str,
    fund_id: str,
    prices: PriceBook,
    session: date,
    *,
    rec: Recorder = WALL,
    horizons: list[int] | None = None,
) -> int:
    """Write every review due on or before `session` that isn't written yet. Returns how many."""
    hs = horizons if horizons is not None else load_agents().review_horizons_days
    written = 0
    for s in subjects(con, owner_id, fund_id):
        for h in hs:
            due = prices.first_session_on_or_after(s.fill_session + timedelta(days=h))
            if due is None or due > session:
                continue
            exists = con.execute(
                "SELECT 1 FROM outcome_reviews WHERE decision_id = ? AND horizon_days = ?",
                (s.decision_id, h),
            ).fetchone()
            if exists:
                continue
            ret, close, frozen, ratio = _return_on(prices, s, due)
            spy = _spy_return(prices, s.fill_session, due)
            path = [
                PathPoint(d, _return_on(prices, s, d)[0], _spy_return(prices, s.fill_session, d))
                for d in prices.sessions(s.fill_session, due)
            ]
            hit, unknown = evaluate(s.exit_triggers, path)
            review_id = rec.new_id()
            con.execute(
                "INSERT INTO outcome_reviews (id, owner_id, decision_id, horizon_days,"
                " price_return, spy_price_return, exit_triggers_fired_json, session, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    review_id,
                    owner_id,
                    s.decision_id,
                    h,
                    ret,
                    spy,
                    orjson.dumps(hit).decode(),
                    due.isoformat(),
                    rec.now(),
                ),
            )
            ledger.append(
                con,
                owner_id,
                fund_id,
                LedgerEventType.OUTCOME_REVIEW,
                {
                    "decision_id": s.decision_id,
                    "horizon_days": h,
                    "ticker": s.ticker,
                    "side": s.side.value,
                    "fill_session": s.fill_session.isoformat(),
                    "fill_price": s.fill_price,
                    "close": close,
                    "close_frozen": frozen,
                    "split_ratio_since_fill": ratio,
                    "price_return": ret,
                    "spy_price_return": spy,
                    "vs_spy": None if spy is None else ret - spy,
                    "exit_triggers_fired": hit,
                    "exit_triggers_not_evaluable": unknown,
                    "price_return_only": True,
                },
                session=due,
                ref_kind="outcome_review",
                ref_id=review_id,
                rec=rec,
            )
            written += 1
    return written
