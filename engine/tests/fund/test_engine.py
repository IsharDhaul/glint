"""The session loop: one NAV per session with SPY, the drawdown brake, mandate versions."""

from datetime import date, timedelta
from pathlib import Path

import pytest

from glint.contracts.enums import FundMode, OrderSide
from glint.contracts.enums import LedgerEventType as T
from glint.contracts.fund import OrderRequest
from glint.fund import engine, ledger, store
from glint.fund import mandate as mandates
from glint.fund.broker import PaperBroker
from glint.fund.clock import ReplayClock
from glint.fund.replay import Scenario, ScenarioOrder, run_scenario
from tests.fund.helpers import fixture_prices, price_book, user_db


def test_one_snapshot_per_session_with_spy_and_advance_is_idempotent(tmp_path: Path) -> None:
    con, owner = user_db(tmp_path / "u.sqlite")
    prices = fixture_prices()
    fund = store.start(con, owner, inception=prices.calendar[2], capital=1_000)
    assert engine.advance(con, owner, fund.id, prices, prices.calendar[0]) == []  # before inception
    done = engine.advance(con, owner, fund.id, prices, prices.latest)
    assert [r.session for r in done] == list(prices.calendar[2:])
    assert engine.advance(con, owner, fund.id, prices, prices.latest) == []
    rows = con.execute("SELECT session, spy_close, nav, drawdown FROM nav_snapshots").fetchall()
    assert len(rows) == 6
    assert rows[0]["spy_close"] == 499.0 and rows[0]["nav"] == 1_000 and rows[0]["drawdown"] == 0
    assert ledger.verify_fund(con, owner, fund.id).ok


def test_drawdown_brake_switches_to_human_once_per_breach(tmp_path: Path) -> None:
    days = [date(2026, 3, 2) + timedelta(days=i) for i in range(7)]
    #             peak  -10%  -16%  -20%  recover  -15% again
    aaa = [100.0, 100.0, 90.0, 84.0, 80.0, 99.0, 84.15]
    prices = price_book(days, {"SPY": [400.0] * 7, "AAA": aaa})
    scenario = Scenario(
        start=days[0],
        capital=10_000,
        orders=[ScenarioOrder(after=days[0], ticker="AAA", side=OrderSide.BUY, quantity=99)],
    )
    con, run = run_scenario(prices, scenario, tmp_path / "u.sqlite")
    changes = ledger.events(con, run.owner_id, run.fund_id, types=(T.MODE_CHANGE,))
    assert [(e.session, e.payload["reason"]) for e in changes] == [
        (days[3], "drawdown_brake"),
        (days[6], "drawdown_brake"),
    ]
    assert all(e.payload["to"] == "human" for e in changes)
    assert store.mode(con, run.owner_id, run.fund_id) is FundMode.HUMAN


def test_brake_turns_autonomous_back_to_human(tmp_path: Path) -> None:
    days = [date(2026, 3, 2) + timedelta(days=i) for i in range(3)]
    prices = price_book(days, {"SPY": [400.0] * 3, "AAA": [100.0, 100.0, 50.0]})
    con, owner = user_db(tmp_path / "u.sqlite")
    fund = store.start(con, owner, inception=days[0], capital=10_000)
    engine.advance(con, owner, fund.id, prices, days[0])

    PaperBroker(con, owner, prices, ReplayClock(prices.calendar, days[0])).submit(
        OrderRequest(fund_id=fund.id, ticker="AAA", side=OrderSide.BUY, quantity=99)
    )
    ledger.append(con, owner, fund.id, T.MODE_CHANGE, {"from": "human", "to": "autonomous"})
    assert store.mode(con, owner, fund.id) is FundMode.AUTONOMOUS
    engine.advance(con, owner, fund.id, prices, days[2])
    (last,) = ledger.events(con, owner, fund.id, types=(T.MODE_CHANGE,), tail=1)
    assert (last.payload["from"], last.payload["to"]) == ("autonomous", "human")
    assert store.mode(con, owner, fund.id) is FundMode.HUMAN


def test_a_tightened_brake_fires_at_the_next_session(tmp_path: Path) -> None:
    """Down 9% under the default brake: nothing. A new mandate version puts the brake at -5%;
    the next session is engaged for the first time, so the brake fires though NAV didn't move."""
    days = [date(2026, 3, 2) + timedelta(days=i) for i in range(4)]
    prices = price_book(days, {"SPY": [400.0] * 4, "AAA": [100.0, 100.0, 90.0, 90.0]})
    con, owner = user_db(tmp_path / "u.sqlite")
    fund = store.start(con, owner, inception=days[0], capital=10_000)
    engine.advance(con, owner, fund.id, prices, days[0])
    PaperBroker(con, owner, prices, ReplayClock(prices.calendar, days[0])).submit(
        OrderRequest(fund_id=fund.id, ticker="AAA", side=OrderSide.BUY, quantity=99)
    )
    engine.advance(con, owner, fund.id, prices, days[2])
    assert ledger.events(con, owner, fund.id, types=(T.MODE_CHANGE,)) == []
    limits = mandates.current_mandate(con, owner, fund.id).limits
    mandates.new_version(con, owner, fund.id, limits.model_copy(update={"drawdown_brake": -0.05}))
    engine.advance(con, owner, fund.id, prices, days[3])
    (change,) = ledger.events(con, owner, fund.id, types=(T.MODE_CHANGE,))
    assert change.session == days[3] and change.payload["reason"] == "drawdown_brake"


def test_opening_a_fund_is_all_or_nothing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    con, owner = user_db(tmp_path / "u.sqlite")
    prices = fixture_prices()

    def boom(*_: object, **__: object) -> None:
        raise RuntimeError("crash while processing the inception session")

    monkeypatch.setattr(engine, "advance", boom)
    with pytest.raises(RuntimeError):
        engine.open_fund(con, owner, prices, capital=1_000, name="x")
    assert store.current(con, owner) is None
    assert con.execute("SELECT count(*) FROM ledger_events").fetchone()[0] == 0


def test_new_mandate_versions_reach_the_ledger_and_the_broker(tmp_path: Path) -> None:
    con, owner = user_db(tmp_path / "u.sqlite")
    prices = fixture_prices()
    fund = store.start(con, owner, inception=prices.calendar[0], capital=100_000)
    engine.advance(con, owner, fund.id, prices, prices.calendar[0])
    limits = mandates.current_mandate(con, owner, fund.id).limits
    mandates.new_version(con, owner, fund.id, limits.model_copy(update={"slippage_bps": 20.0}))

    PaperBroker(con, owner, prices, ReplayClock(prices.calendar, prices.calendar[0])).submit(
        OrderRequest(fund_id=fund.id, ticker="AAA", side=OrderSide.BUY, quantity=1)
    )
    engine.advance(con, owner, fund.id, prices, prices.calendar[1])
    versions = [
        e.payload["version"] for e in ledger.events(con, owner, fund.id, types=(T.MANDATE_VERSION,))
    ]
    assert versions == [1, 2]
    price, bps = con.execute("SELECT price, slippage_bps FROM fills").fetchone()
    assert bps == 20.0 and price == pytest.approx(101.0 * 1.002)


def test_one_fund_per_owner(tmp_path: Path) -> None:
    con, owner = user_db(tmp_path / "u.sqlite")
    store.start(con, owner, inception=date(2026, 1, 2))
    with pytest.raises(store.FundExistsError):
        store.start(con, owner, inception=date(2026, 1, 2))
    f = store.current(con, owner)
    assert f is not None and f.starting_capital == 1_000_000  # config/mandate.yaml
    first = ledger.events(con, owner, f.id)
    assert [e.event_type for e in first] == [T.FUND_INIT, T.MANDATE_VERSION]
    assert first[0].payload["paper_only"] is True
