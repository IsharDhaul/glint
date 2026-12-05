"""The invariants themselves catch what they claim to (WT-26: written before the fund code)."""

from datetime import date

from glint.contracts.enums import OrderSide
from glint.fund import invariants as inv
from glint.fund.ledger import ChainCheck

D = date(2026, 1, 6)


def facts(**change: object) -> inv.SessionFacts:
    base: dict[str, object] = {
        "session": D,
        "stored_cash": 500.0,
        "stored_positions_value": 1_000.0,
        "stored_nav": 1_500.0,
        "cash": 500.0,
        "holdings": {"AAA": 10.0},
        "closes": {"AAA": 100.0},
    }
    base.update(change)
    return inv.SessionFacts(**base)  # pyright: ignore[reportArgumentType]


def test_nav_identity_holds() -> None:
    assert inv.nav_identity(facts()) == []


def test_nav_identity_catches_a_wrong_nav_cash_or_positions_value() -> None:
    assert inv.nav_identity(facts(stored_nav=1_500.01))
    assert inv.nav_identity(facts(stored_cash=500.01, stored_nav=1_500.01))
    assert inv.nav_identity(facts(closes={"AAA": 100.01}))
    assert inv.nav_identity(facts(holdings={"AAA": 10.0001}))


def test_nav_identity_needs_a_close_for_every_holding() -> None:
    found = inv.nav_identity(facts(closes={"AAA": None}))
    assert found and "no close" in found[0].detail


def test_nav_identity_tolerates_only_float_noise() -> None:
    assert inv.nav_identity(facts(stored_nav=1_500.0 + 1e-9)) == []
    assert inv.nav_identity(facts(stored_nav=1_500.0 + 1e-5))


def test_cash_and_shorts() -> None:
    assert inv.cash_never_negative(facts()) == []
    assert inv.cash_never_negative(facts(cash=-0.01, stored_cash=-0.01))
    (v,) = inv.cash_never_negative(facts(holdings={"AAA": -1.0}))
    assert v.invariant == "no_short_positions"


def fill(price: float, side: OrderSide = OrderSide.BUY, session: date = D) -> inv.FillFacts:
    return inv.FillFacts("f1", "AAA", side, price, 5.0, session)


def test_fill_at_close_with_slippage_each_way() -> None:
    sessions = {D}
    assert inv.fill_at_close(fill(100.05), 100.0, sessions) == []
    assert inv.fill_at_close(fill(99.95, OrderSide.SELL), 100.0, sessions) == []
    assert inv.fill_at_close(fill(100.0), 100.0, sessions)  # slippage missing
    assert inv.fill_at_close(fill(100.05, OrderSide.SELL), 100.0, sessions)  # wrong side


def test_fill_only_on_a_session_with_a_close() -> None:
    assert inv.fill_at_close(fill(100.05, session=date(2026, 1, 4)), 100.0, {D})
    assert inv.fill_at_close(fill(100.05), None, {D})


def test_chain() -> None:
    assert inv.chain_verifies(ChainCheck(True, 3)) == []
    (v,) = inv.chain_verifies(ChainCheck(False, 1, 2, "hash does not match"))
    assert "seq 2" in str(v)
