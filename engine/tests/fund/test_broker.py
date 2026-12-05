"""The paper broker (WT-26 step 2): next close plus slippage, rejections with reasons."""

import sqlite3
from datetime import date
from pathlib import Path

import pytest

from glint.contracts.enums import LedgerEventType as T
from glint.contracts.enums import OrderSide
from glint.contracts.fund import OrderRequest
from glint.contracts.protocols import Broker
from glint.fund import engine, ledger, store
from glint.fund.broker import PaperBroker, pending_orders
from glint.fund.clock import ReplayClock
from glint.fund.prices import PriceBook
from tests.fund.helpers import fixture_prices, price_book, user_db

D = [date(2026, 1, d) for d in (2, 5, 6, 7, 8, 9, 12, 13)]


@pytest.fixture
def setup(tmp_path: Path) -> tuple[sqlite3.Connection, str, str, PriceBook]:
    con, owner = user_db(tmp_path / "u.sqlite")
    prices = fixture_prices()
    fund = store.start(con, owner, inception=D[0], capital=100_000)
    engine.advance(con, owner, fund.id, prices, D[0])
    return con, owner, fund.id, prices


def broker_at(s: tuple[sqlite3.Connection, str, str, PriceBook], day: date) -> PaperBroker:
    con, owner, _, prices = s
    return PaperBroker(con, owner, prices, ReplayClock(prices.calendar, day))


def order(fund_id: str, ticker: str, q: float, side: OrderSide = OrderSide.BUY) -> OrderRequest:
    return OrderRequest(fund_id=fund_id, ticker=ticker, side=side, quantity=q)


def test_paper_broker_is_a_broker(setup: tuple[sqlite3.Connection, str, str, PriceBook]) -> None:
    assert isinstance(broker_at(setup, D[0]), Broker)


def test_fills_at_the_next_close_plus_slippage(
    setup: tuple[sqlite3.Connection, str, str, PriceBook],
) -> None:
    con, owner, fid, prices = setup
    ack = broker_at(setup, D[0]).submit(order(fid, "aaa", 10))
    assert ack.accepted and ack.session == D[1] and ack.reason is None
    assert con.execute("SELECT count(*) FROM fills").fetchone()[0] == 0  # nothing until D[1]
    engine.advance(con, owner, fid, prices, D[1])
    (f,) = broker_at(setup, D[1]).fills(fid)
    assert (f.ticker, f.quantity, f.session) == ("AAA", 10, D[1])
    assert f.price == pytest.approx(101.0 * 1.0005)


@pytest.mark.parametrize(
    "case",
    [
        ("DDD", 1, OrderSide.BUY, D[0], "no bars"),
        ("AAA", 0.9, OrderSide.BUY, D[0], "less than one whole share"),
        ("AAA", 1, OrderSide.SELL, D[0], "holds 0"),
        ("CCC", 1, OrderSide.BUY, D[5], "stopped trading"),
    ],
)
def test_rejected_at_submit_with_a_reason(
    setup: tuple[sqlite3.Connection, str, str, PriceBook],
    case: tuple[str, float, OrderSide, date, str],
) -> None:
    ticker, q, side, day, reason = case
    con, owner, fid, _ = setup
    ack = broker_at(setup, day).submit(order(fid, ticker, q, side))
    assert not ack.accepted and ack.reason is not None and reason in ack.reason
    assert con.execute("SELECT count(*) FROM orders").fetchone()[0] == 0
    (e,) = ledger.events(con, owner, fid, types=(T.ORDER_REJECTED,))
    assert e.payload["reason"] == ack.reason and e.payload["stage"] == "submit"


def test_whole_shares_rounded_down(setup: tuple[sqlite3.Connection, str, str, PriceBook]) -> None:
    con, _, fid, _ = setup
    broker_at(setup, D[0]).submit(order(fid, "AAA", 12.9999))
    broker_at(setup, D[0]).submit(order(fid, "AAA", 12.9999999999))  # float noise: 13
    assert [r[0] for r in con.execute("SELECT quantity FROM orders ORDER BY created_at")] == [
        12.0,
        13.0,
    ]


def test_sell_cannot_exceed_holdings_net_of_pending_sells(
    setup: tuple[sqlite3.Connection, str, str, PriceBook],
) -> None:
    con, owner, fid, prices = setup
    broker_at(setup, D[0]).submit(order(fid, "AAA", 10))
    engine.advance(con, owner, fid, prices, D[1])
    b = broker_at(setup, D[1])
    assert b.submit(order(fid, "AAA", 6, OrderSide.SELL)).accepted
    second = b.submit(order(fid, "AAA", 6, OrderSide.SELL))
    assert not second.accepted and "holds 4" in (second.reason or "")
    assert b.submit(order(fid, "AAA", 4, OrderSide.SELL)).accepted  # the rest: exact


def test_sells_fill_before_buys_so_proceeds_pay(
    setup: tuple[sqlite3.Connection, str, str, PriceBook],
) -> None:
    con, owner, fid, prices = setup
    broker_at(setup, D[0]).submit(order(fid, "AAA", 900))  # ~90.9k of 100k
    engine.advance(con, owner, fid, prices, D[1])
    b = broker_at(setup, D[1])
    b.submit(order(fid, "BBB", 1500))  # ~72k: only affordable after the sale
    b.submit(order(fid, "AAA", 900, OrderSide.SELL))
    engine.advance(con, owner, fid, prices, D[2])
    sides = [
        r[0] for r in con.execute("SELECT side FROM fills WHERE session = ?", (D[2].isoformat(),))
    ]
    assert sorted(sides) == ["buy", "sell"]
    assert ledger.events(con, owner, fid, types=(T.ORDER_REJECTED,)) == []


def test_live_order_waits_for_the_next_real_session(tmp_path: Path) -> None:
    """Live, the build ends at Friday's close: the order expects Monday. Monday is a holiday,
    so it fills at Tuesday's close, the first session on or after it."""
    con, owner = user_db(tmp_path / "u.sqlite")
    fri = date(2026, 1, 16)
    early = price_book([fri], {"SPY": [500.0], "AAA": [10.0]})
    fund = store.start(con, owner, inception=fri, capital=1_000)
    engine.advance(con, owner, fund.id, early, fri)
    ack = PaperBroker(con, owner, early, ReplayClock(early.calendar, fri)).submit(
        order(fund.id, "AAA", 5)
    )
    assert ack.session == date(2026, 1, 19)  # expected: Monday
    later = price_book([fri, date(2026, 1, 20)], {"SPY": [500.0, 501.0], "AAA": [10.0, 11.0]})
    engine.advance(con, owner, fund.id, later, date(2026, 1, 20))
    (row,) = con.execute("SELECT session, price FROM fills").fetchall()
    assert row["session"] == "2026-01-20" and row["price"] == pytest.approx(11.0 * 1.0005)
    assert pending_orders(con, owner, fund.id) == []
