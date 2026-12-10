"""The invariants hold on every replayed session (WT-26 acceptance, box 1).

A fixed scenario over hand-made prices, plus random scenarios (hypothesis) over random price
paths with splits, names that stop trading and orders that can't all be paid for. After each
replay the audit re-derives every session from scratch: NAV = cash + Σ quantity × close, fills
only at closes, cash never negative, the hash chain verifies.
"""

import tempfile
from datetime import date, timedelta
from pathlib import Path

from hypothesis import HealthCheck, example, given, settings
from hypothesis import strategies as st

from glint.contracts.enums import LedgerEventType as T
from glint.contracts.enums import OrderSide
from glint.fund import ledger, store
from glint.fund.audit import audit
from glint.fund.prices import Split
from glint.fund.replay import Scenario, ScenarioOrder, load_scenario, run_scenario
from tests.fund.helpers import SCENARIO_YAML, fixture_prices, price_book


def test_fixed_scenario_holds_every_invariant(tmp_path: Path) -> None:
    prices = fixture_prices()
    con, run = run_scenario(prices, load_scenario(SCENARIO_YAML), tmp_path / "u.sqlite")
    assert run.audit is not None
    assert run.audit.violations == []
    assert run.audit.chain.ok
    assert run.audit.sessions == len(prices.calendar)
    assert run.audit.fills == 6

    evs = ledger.events(con, run.owner_id, run.fund_id)
    rejected = [e.payload for e in evs if e.event_type is T.ORDER_REJECTED]
    assert [(r["ticker"], r["stage"]) for r in rejected] == [
        ("CCC", "fill"),
        ("DDD", "submit"),
        ("AAA", "fill"),
    ]
    assert "no close on 2026-01-08" in rejected[0]["reason"]
    assert "no bars" in rejected[1]["reason"]
    assert "not enough cash" in rejected[2]["reason"]
    frozen = [e for e in evs if e.event_type is T.TICKER_FROZEN]
    assert [(e.session, e.payload["ticker"]) for e in frozen] == [(date(2026, 1, 8), "CCC")]
    (split,) = [e for e in evs if e.event_type is T.SPLIT_ADJUSTMENT]
    assert split.payload["quantity_before"] == 400 and split.payload["quantity_after"] == 800
    # every fill is at the close of the session after its order
    acks = {a.order_id: a for _, a in run.acks if a.accepted}
    for f in con.execute("SELECT order_id, session FROM fills").fetchall():
        assert acks[f["order_id"]].session == date.fromisoformat(f["session"])


def test_audit_catches_a_tampered_snapshot(tmp_path: Path) -> None:
    prices = fixture_prices()
    con, run = run_scenario(prices, load_scenario(SCENARIO_YAML), tmp_path / "u.sqlite")
    con.execute("DROP TRIGGER nav_snapshots_no_update")
    con.execute("UPDATE nav_snapshots SET nav = nav + 0.01 WHERE session = '2026-01-07'")
    found = audit(con, run.owner_id, run.fund_id, prices).violations
    assert sorted((v.invariant, v.session) for v in found) == [
        ("nav_identity", date(2026, 1, 7)),
        ("rows_match_events", date(2026, 1, 7)),  # the row no longer equals its hashed event
    ]


def test_audit_catches_an_edited_starting_capital(tmp_path: Path) -> None:
    prices = fixture_prices()
    con, run = run_scenario(prices, load_scenario(SCENARIO_YAML), tmp_path / "u.sqlite")
    con.execute("DROP TRIGGER IF EXISTS funds_no_update")
    con.execute("UPDATE funds SET starting_capital = 1000000")
    result = audit(con, run.owner_id, run.fund_id, prices)
    assert [v.invariant for v in result.violations] == ["rows_match_events"]
    assert "FUND_INIT says 100,000.00" in result.violations[0].detail
    # every reader takes capital from the hashed event, never the edited row
    assert store.get(con, run.owner_id, run.fund_id).starting_capital == 100_000


def test_audit_catches_a_fill_row_that_disagrees_with_its_event(tmp_path: Path) -> None:
    prices = fixture_prices()
    con, run = run_scenario(prices, load_scenario(SCENARIO_YAML), tmp_path / "u.sqlite")
    con.execute("DROP TRIGGER fills_no_update")
    con.execute("UPDATE fills SET quantity = quantity + 1 WHERE ticker = 'CCC'")
    invariants = {v.invariant for v in audit(con, run.owner_id, run.fund_id, prices).violations}
    assert "rows_match_events" in invariants and "nav_identity" in invariants


def test_audit_catches_a_split_the_session_loop_missed(tmp_path: Path) -> None:
    prices = fixture_prices()
    con, run = run_scenario(prices, load_scenario(SCENARIO_YAML), tmp_path / "u.sqlite")
    con.execute("DROP TRIGGER IF EXISTS ledger_events_no_delete")
    con.execute("DELETE FROM ledger_events WHERE event_type = 'split_adjustment'")
    invariants = {v.invariant for v in audit(con, run.owner_id, run.fund_id, prices).violations}
    assert "holdings_match_splits" in invariants and "hash_chain" in invariants


def test_audit_catches_a_fill_off_the_close(tmp_path: Path) -> None:
    prices = fixture_prices()
    con, run = run_scenario(prices, load_scenario(SCENARIO_YAML), tmp_path / "u.sqlite")
    con.execute("DROP TRIGGER fills_no_update")
    con.execute("UPDATE fills SET price = price + 0.5 WHERE ticker = 'AAA' AND side = 'sell'")
    invariants = {v.invariant for v in audit(con, run.owner_id, run.fund_id, prices).violations}
    assert "fill_at_close" in invariants and "nav_identity" in invariants


# --- random scenarios ---------------------------------------------------------------------------

START = date(2026, 3, 2)
TICKERS = ("AAA", "BBB", "CCC")


@st.composite
def scenarios(
    draw: st.DrawFn,
) -> tuple[list[date], dict[str, list[float]], dict[str, list[Split]], Scenario]:
    n = draw(st.integers(min_value=3, max_value=14))
    days = [START + timedelta(days=i) for i in range(n)]
    closes: dict[str, list[float]] = {"SPY": [400.0 * (1 + 0.01 * i) for i in range(n)]}
    splits: dict[str, list[Split]] = {}
    for t in TICKERS:
        life = draw(st.integers(min_value=1, max_value=n))  # stops trading after `life` sessions
        moves = draw(st.lists(st.floats(-0.2, 0.2), min_size=life, max_size=life))
        price = draw(st.floats(1.0, 500.0))
        series: list[float] = []
        for m in moves:
            price = max(0.01, price * (1 + m))
            series.append(round(price, 4))
        if life > 2 and draw(st.booleans()):
            at = draw(st.integers(min_value=1, max_value=life - 1))
            ratio = draw(st.sampled_from([(1.0, 2.0), (1.0, 3.0), (10.0, 1.0), (2.0, 3.0)]))
            series = series[:at] + [c * ratio[0] / ratio[1] for c in series[at:]]
            splits[t] = [Split(days[at], ratio[0], ratio[1])]
        closes[t] = series
    orders = draw(
        st.lists(
            st.builds(
                ScenarioOrder,
                after=st.sampled_from(days),
                ticker=st.sampled_from((*TICKERS, "ZZZ")),
                side=st.sampled_from(list(OrderSide)),
                quantity=st.floats(0.5, 3000.0),
            ),
            max_size=12,
        )
    )
    capital = draw(st.sampled_from([10_000.0, 100_000.0, 1_000_000.0]))
    return days, closes, splits, Scenario(start=START, capital=capital, orders=orders)


_DAYS5 = [START + timedelta(days=i) for i in range(5)]
FRACTION_AFTER_REVERSE_SPLIT = (
    # Buy 2 CCC at 1.00; sell 1 is placed before the 10-for-1 reverse split and fills after it,
    # as 0.1 of a share: the broker once wrote a zero-quantity fill here (fix/broker-split-fraction).
    _DAYS5,
    {
        "SPY": [400.0 * (1 + 0.01 * i) for i in range(5)],
        "CCC": [1.0, 1.0, 1.0, 10.0, 10.0],
    },
    {"CCC": [Split(_DAYS5[3], 10.0, 1.0)]},
    Scenario(
        start=START,
        capital=10_000.0,
        orders=[
            ScenarioOrder(after=_DAYS5[0], ticker="CCC", side=OrderSide.BUY, quantity=2.0),
            ScenarioOrder(after=_DAYS5[2], ticker="CCC", side=OrderSide.SELL, quantity=1.0),
        ],
    ),
)


@settings(max_examples=60, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(scenarios())
@example(FRACTION_AFTER_REVERSE_SPLIT)
def test_every_replayed_session_holds_every_invariant(
    case: tuple[list[date], dict[str, list[float]], dict[str, list[Split]], Scenario],
) -> None:
    days, closes, splits, scenario = case
    prices = price_book(days, closes, splits=splits)
    with tempfile.TemporaryDirectory() as d:
        con, run = run_scenario(prices, scenario, Path(d) / "u.sqlite")
        try:
            assert run.audit is not None
            assert run.audit.violations == [], [str(v) for v in run.audit.violations]
            assert run.audit.sessions == len(days)
        finally:
            con.close()
