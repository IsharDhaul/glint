"""Outcome reviews at 30 and 90 days (WT-26 step 6)."""

from datetime import date, timedelta
from pathlib import Path

import orjson
import pytest

from glint.contracts.enums import LedgerEventType as T
from glint.contracts.enums import OrderSide
from glint.contracts.fund import OrderRequest
from glint.fund import engine, ledger, reviews, store
from glint.fund.broker import PaperBroker
from glint.fund.clock import ReplayClock
from glint.fund.prices import Split
from tests.fund.helpers import add_decision, price_book, user_db


def test_trigger_grammar() -> None:
    assert reviews.parse_trigger("stop_loss:-0.15") == reviews.Trigger(
        "stop_loss", -0.15, "stop_loss:-0.15"
    )
    assert reviews.parse_trigger(" take_profit : 0.25 ") is not None
    assert reviews.parse_trigger("lag_spy:-0.1") is not None
    assert reviews.parse_trigger("sell if margins fall") is None
    assert reviews.parse_trigger("stop_loss:fifteen") is None
    path = [reviews.PathPoint(date(2026, 1, 1), -0.16, 0.0)]
    fired, unknown = reviews.evaluate(["stop_loss:-0.15", "take_profit:0.2", "vibes"], path)
    assert fired == ["stop_loss:-0.15"] and unknown == ["vibes"]


def test_reviews_at_30_and_90_days_against_spy(tmp_path: Path) -> None:
    """Daily sessions for 120 days. AAA buys at 100 (fill at day 1 close), falls to 80 by day 10
    (stop_loss fires), splits 2-for-1 at day 50, and ends where it started on a split basis."""
    start = date(2026, 1, 1)
    days = [start + timedelta(days=i) for i in range(121)]
    aaa: list[float] = []
    for i in range(121):
        px = 100.0 if i < 5 else 80.0 if i < 20 else 120.0
        aaa.append(px / 2 if i >= 50 else px)
    spy = [400.0 + i for i in range(121)]
    prices = price_book(days, {"SPY": spy, "AAA": aaa}, splits={"AAA": [Split(days[50], 1, 2)]})
    con, owner = user_db(tmp_path / "u.sqlite")
    fund = store.start(con, owner, inception=days[0], capital=100_000)
    engine.advance(con, owner, fund.id, prices, days[0])
    did = add_decision(
        con, owner, fund.id, "AAA", ["stop_loss:-0.15", "take_profit:0.5", "lag_spy:-0.3", "if sad"]
    )
    PaperBroker(con, owner, prices, ReplayClock(prices.calendar, days[0])).submit(
        OrderRequest(
            fund_id=fund.id, ticker="AAA", side=OrderSide.BUY, quantity=100, decision_id=did
        )
    )
    engine.advance(con, owner, fund.id, prices, days[-1])
    rows = con.execute(
        "SELECT horizon_days, price_return, spy_price_return, exit_triggers_fired_json, session"
        " FROM outcome_reviews ORDER BY horizon_days"
    ).fetchall()
    fill_price = 100.0 * 1.0005  # filled at day 1's close
    assert [r["horizon_days"] for r in rows] == [30, 90]
    assert [r["session"] for r in rows] == [days[31].isoformat(), days[91].isoformat()]
    for r, d in zip(rows, (31, 91), strict=True):
        assert r["price_return"] == pytest.approx(120.0 / fill_price - 1)  # split-adjusted
        assert r["spy_price_return"] == pytest.approx(spy[d] / spy[1] - 1)
        assert orjson.loads(r["exit_triggers_fired_json"]) == ["stop_loss:-0.15"]
    evs = ledger.events(con, owner, fund.id, types=(T.OUTCOME_REVIEW,))
    assert [e.payload["exit_triggers_not_evaluable"] for e in evs] == [["if sad"], ["if sad"]]
    assert all(e.payload["price_return_only"] for e in evs)
    # never twice
    assert reviews.run(con, owner, fund.id, prices, days[-1]) == 0


def test_no_review_without_a_decision(tmp_path: Path) -> None:
    days = [date(2026, 1, 1) + timedelta(days=i) for i in range(40)]
    prices = price_book(days, {"SPY": [1.0] * 40, "AAA": [1.0] * 40})
    con, owner = user_db(tmp_path / "u.sqlite")
    fund = store.start(con, owner, inception=days[0], capital=100)
    engine.advance(con, owner, fund.id, prices, days[0])
    PaperBroker(con, owner, prices, ReplayClock(prices.calendar, days[0])).submit(
        OrderRequest(fund_id=fund.id, ticker="AAA", side=OrderSide.BUY, quantity=10)
    )
    engine.advance(con, owner, fund.id, prices, days[-1])
    assert con.execute("SELECT count(*) FROM outcome_reviews").fetchone()[0] == 0
