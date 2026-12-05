"""A split between entry and today leaves NAV unchanged (WT-26 acceptance, box 3)."""

from datetime import date
from pathlib import Path

import pytest

from glint.contracts.enums import LedgerEventType as T
from glint.contracts.enums import OrderSide
from glint.fund import ledger
from glint.fund.book import book_at
from glint.fund.prices import Split
from glint.fund.replay import Scenario, ScenarioOrder, run_scenario
from tests.fund.helpers import price_book

DAYS = [date(2026, 2, d) for d in (2, 3, 4, 5, 6)]


@pytest.mark.parametrize(
    ("split_from", "split_to"),
    [(1.0, 2.0), (1.0, 3.0), (10.0, 1.0), (2.0, 3.0), (1.0, 1.5)],
)
def test_split_between_entry_and_today_leaves_nav_unchanged(
    tmp_path: Path, split_from: float, split_to: float
) -> None:
    """Bought at the 02-03 close; the split takes effect at 02-05's open; the company's value is
    flat throughout, so its unadjusted close moves by exactly the split and nothing else."""
    pre = 90.0
    post = pre * split_from / split_to
    prices = price_book(
        DAYS,
        {"SPY": [400.0] * 5, "AAA": [pre, pre, pre, post, post]},
        splits={"AAA": [Split(DAYS[3], split_from, split_to)]},
    )
    scenario = Scenario(
        start=DAYS[0],
        capital=100_000,
        orders=[ScenarioOrder(after=DAYS[0], ticker="AAA", side=OrderSide.BUY, quantity=500)],
    )
    con, run = run_scenario(prices, scenario, tmp_path / "u.sqlite")
    navs = [s.nav for s in run.sessions]
    assert navs[2] == pytest.approx(navs[3], abs=1e-6)  # across the split
    assert navs[3] == pytest.approx(navs[4], abs=1e-6)
    assert run.audit is not None and run.audit.violations == []

    (adj,) = ledger.events(con, run.owner_id, run.fund_id, types=(T.SPLIT_ADJUSTMENT,))
    assert adj.session == DAYS[3]
    assert adj.payload["quantity_after"] == pytest.approx(500 * split_to / split_from)
    cost = con.execute("SELECT price FROM fills").fetchone()[0] * 500
    b = book_at(con, run.owner_id, run.fund_id, 100_000)
    assert b.positions["AAA"].cost == pytest.approx(cost)  # the split leaves cost unchanged


def test_an_order_placed_before_a_split_fills_on_the_new_basis(tmp_path: Path) -> None:
    """Placed after 02-04's close for 100 shares; the 2-for-1 split lands at 02-05's open, so
    the fill is 200 shares at the post-split close: the same money."""
    prices = price_book(
        DAYS,
        {"SPY": [400.0] * 5, "AAA": [90.0, 90.0, 90.0, 45.0, 45.0]},
        splits={"AAA": [Split(DAYS[3], 1, 2)]},
    )
    scenario = Scenario(
        start=DAYS[0],
        capital=100_000,
        orders=[ScenarioOrder(after=DAYS[2], ticker="AAA", side=OrderSide.BUY, quantity=100)],
    )
    con, run = run_scenario(prices, scenario, tmp_path / "u.sqlite")
    q, price, session = con.execute("SELECT quantity, price, session FROM fills").fetchone()
    assert (q, session) == (200.0, DAYS[3].isoformat())
    assert price == pytest.approx(45.0 * 1.0005)
    assert run.audit is not None and run.audit.violations == []


def test_a_split_dated_on_a_non_session_is_applied_at_the_next_session(tmp_path: Path) -> None:
    """A split executed on Saturday 02-07 reaches the book at Monday 02-09's open."""
    days = [*DAYS, date(2026, 2, 9)]
    prices = price_book(
        days,
        {"SPY": [400.0] * 6, "AAA": [90.0] * 5 + [45.0]},
        splits={"AAA": [Split(date(2026, 2, 7), 1, 2)]},
    )
    scenario = Scenario(
        start=days[0],
        capital=100_000,
        orders=[ScenarioOrder(after=days[0], ticker="AAA", side=OrderSide.BUY, quantity=500)],
    )
    con, run = run_scenario(prices, scenario, tmp_path / "u.sqlite")
    (adj,) = ledger.events(con, run.owner_id, run.fund_id, types=(T.SPLIT_ADJUSTMENT,))
    assert adj.session == days[5] and adj.payload["execution_date"] == "2026-02-07"
    assert adj.payload["quantity_after"] == 1000
    assert run.sessions[4].nav == pytest.approx(run.sessions[5].nav, abs=1e-6)
    assert run.audit is not None and run.audit.violations == []


def test_a_reverse_split_before_a_buy_fills_rounds_down_to_whole_shares(tmp_path: Path) -> None:
    """1-for-10 at 02-05's open: 25 shares ordered become 2 (not 2.5); 5 become 0.5, rejected."""
    prices = price_book(
        DAYS,
        {"SPY": [400.0] * 5, "AAA": [90.0, 90.0, 90.0, 900.0, 900.0]},
        splits={"AAA": [Split(DAYS[3], 10, 1)]},
    )
    scenario = Scenario(
        start=DAYS[0],
        capital=100_000,
        orders=[
            ScenarioOrder(after=DAYS[2], ticker="AAA", side=OrderSide.BUY, quantity=25),
            ScenarioOrder(after=DAYS[2], ticker="AAA", side=OrderSide.BUY, quantity=5),
        ],
    )
    con, run = run_scenario(prices, scenario, tmp_path / "u.sqlite")
    assert [r[0] for r in con.execute("SELECT quantity FROM fills").fetchall()] == [2.0]
    (rej,) = ledger.events(con, run.owner_id, run.fund_id, types=(T.ORDER_REJECTED,))
    assert "less than one whole share" in rej.payload["reason"]
    assert run.audit is not None and run.audit.violations == []
