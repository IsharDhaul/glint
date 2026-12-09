"""Shadow books (WT-63 step 2): the no-look-ahead rule, and hand-computed books to 1e-9.

Every expected number below is arithmetic on the fixture's closes (tests/scorecard/helpers.py),
written out by hand, never taken from the code under test. Buys fill at close × 1.0005 and
sells at close × 0.9995 (the default mandate's 5 bps), one session after they are placed.
"""

from datetime import UTC, date, datetime, timedelta, timezone

import pytest

from glint.contracts.fund import Mandate
from glint.fund.mandate import default_limits
from glint.scorecard import shadow
from glint.scorecard.shadow import ScreenRun, ShadowResult
from tests.scorecard.helpers import CAPITAL, RUNS, D, after_close, prices, run

MANDATE = Mandate(
    fund_id="f", version=1, limits=default_limits(), created_at=datetime(2026, 1, 1, tzinfo=UTC)
)
BUY, SELL = 1.0005, 0.9995


def equal_weight(runs: list[ScreenRun], sessions: list[date] | None = None) -> ShadowResult:
    book, days = prices(), sessions or D
    decide = shadow.equal_weight(days, book, MANDATE.limits.cash_floor, rebalance_day=1)
    return shadow.simulate(days, CAPITAL, runs, book, MANDATE, decide=decide)


def screen_rules(runs: list[ScreenRun], top_n: int = 10, exit_rank: int = 20) -> ShadowResult:
    book = prices()
    decide = shadow.screen_rules(book, MANDATE, top_n, exit_rank)
    return shadow.simulate(D, CAPITAL, runs, book, MANDATE, decide=decide, ranked_only=True)


def values(result: ShadowResult) -> list[float]:
    return [v for _, v, _ in result.points]


# --- no look-ahead (N2) ---------------------------------------------------------------------------


def test_a_run_dated_after_a_session_is_never_used_for_it() -> None:
    early, late = run("Alpha", D[0], ["AAA"]), run("Alpha", D[3], ["BBB"])
    for i, session in enumerate(D):
        usable = shadow.usable_runs([late, early], session)
        assert all(r.run_date <= session for r in usable)
        assert usable == [early if i < 3 else late]
    assert shadow.usable_runs([late], D[2]) == []  # nothing before it: no run, never the later


def test_the_run_date_is_its_utc_date() -> None:
    """23:30 in New York on D[2] is already D[3] in UTC: usable from D[3], not D[2]."""
    new_york = timezone(timedelta(hours=-5))
    r = run("Alpha", D[2], ["AAA"], at=datetime(2026, 1, 28, 23, 30, tzinfo=new_york))
    assert r.run_date == D[3]
    assert shadow.usable_runs([r], D[2]) == [] and shadow.usable_runs([r], D[3]) == [r]


def test_a_later_run_changes_nothing_before_its_date() -> None:
    """The book with a run dated D[6] in the database is, through D[6], the book without it; and
    a run dated after the last session changes nothing at all."""
    without, with_later = equal_weight(RUNS[:2]), equal_weight(RUNS)
    assert values(with_later)[:7] == values(without)[:7]
    future = run("Gamma", D[-1] + timedelta(days=1), ["DDD"])
    assert values(equal_weight([*RUNS, future])) == values(with_later)
    assert screen_rules([*RUNS, future]).holdings == screen_rules(RUNS).holdings
    assert future.run_id not in equal_weight([*RUNS, future]).uses


def test_a_book_never_trades_on_a_run_before_it_is_dated() -> None:
    """Only a run dated D[3] exists: cash through D[3], the first fill at D[4]'s close."""
    result = equal_weight([run("Alpha", D[3], ["AAA"])])
    assert values(result)[:4] == [CAPITAL] * 4
    assert result.first_fill == D[4] and result.sessions_without_run == 3


# --- equal-weight screen: two screens, a split, a month boundary ---------------------------------


def test_equal_weight_book_matches_the_hand_computation() -> None:
    result = equal_weight(RUNS)
    # D[0]: Alpha's run (AAA, BBB), 47.5% each of 100,000: 475 AAA at 100, 950 BBB at 50.
    # D[1]: both fill.
    cash = CAPITAL - 475 * 102 * BUY - 950 * 51 * BUY
    assert cash == pytest.approx(3051.55, abs=1e-9)
    expected = [
        CAPITAL,
        cash + 475 * 102 + 950 * 51,
        cash + 475 * 104 + 950 * 52,  # Beta's run is usable from D[2]; no rebalance until Feb
        cash + 475 * 103 + 950 * 50,
        cash + 475 * 105 + 1900 * 26,  # BBB 2-for-1 at the open: 950 -> 1,900 shares
        cash + 475 * 106 + 1900 * 27,  # D[5], 2 Feb: the month's rebalance is decided
    ]
    assert expected[5] == pytest.approx(104701.55, abs=1e-9)
    # Three names now (AAA, BBB, CCC): 0.95 / 3 of 104,701.55 = 33,155.49 each, whole shares:
    # AAA 312 at 106, BBB 1,227 at 27, CCC 1,507 at 22. Sell 163 AAA and 673 BBB, buy 1,507 CCC.
    assert (33155.49 // 106, 33155.49 // 27, 33155.49 // 22) == (312, 1227, 1507)
    cash += 163 * 108 * SELL + 673 * 26.5 * SELL - 1507 * 22.5 * BUY  # fills at D[6]
    assert cash == pytest.approx(4547.877, abs=1e-9)
    expected += [
        cash + 312 * 108 + 1227 * 26.5 + 1507 * 22.5,
        cash + 312 * 107 + 1227 * 27.5 + 1507 * 23,
        cash + 312 * 110 + 1227 * 28 + 1507 * 22,
        cash + 312 * 112 + 1227 * 28.5 + 1507 * 24,
    ]
    assert expected[-1] == pytest.approx(110629.377, abs=1e-9)
    assert values(result) == pytest.approx(expected, abs=1e-9)
    assert result.holdings == {"AAA": 312.0, "BBB": 1227.0, "CCC": 1507.0}
    assert result.cash == pytest.approx(cash, abs=1e-9)
    traded = (475 * 102 + 950 * 51 + 1507 * 22.5) * BUY + (163 * 108 + 673 * 26.5) * SELL
    assert result.traded == pytest.approx(traded, abs=1e-9)
    assert result.first_fill == D[1] and result.rejected == [] and result.pending == []


def test_runs_used_and_carried_forward() -> None:
    result = equal_weight(RUNS)
    alpha0, beta, alpha6 = (result.uses[r.run_id] for r in RUNS)
    assert (alpha0.first_session, alpha0.last_session, alpha0.sessions) == (D[0], D[5], 6)
    assert (beta.first_session, beta.last_session, beta.sessions) == (D[2], D[9], 8)
    assert (alpha6.first_session, alpha6.last_session, alpha6.sessions) == (D[6], D[9], 4)
    assert result.sessions_without_run == 0


# --- screen-only rules ---------------------------------------------------------------------------


def test_screen_rules_book_matches_the_hand_computation() -> None:
    result = screen_rules(RUNS)  # top 10 enter at 0.95 / 10 = 9.5% each
    # D[0]: AAA (rank 1) and BBB (rank 2): 9,500 each -> 95 AAA at 100, 190 BBB at 50.
    cash = CAPITAL - 95 * 102 * BUY - 190 * 51 * BUY  # fills at D[1]
    assert cash == pytest.approx(80610.31, abs=1e-9)
    expected = [CAPITAL, cash + 95 * 102 + 190 * 51, cash + 95 * 104 + 190 * 52]
    # D[2]: Beta's run ranks CCC first. 9.5% of 100,370.31 = 9,535.18 -> 454 CCC at 21.
    assert expected[2] == pytest.approx(100370.31, abs=1e-9) and 9535.18 // 21 == 454
    cash -= 454 * 21.5 * BUY  # fills at D[3]
    expected += [
        cash + 95 * 103 + 190 * 50 + 454 * 21.5,
        cash + 95 * 105 + 380 * 26 + 454 * 22,  # BBB split: 190 -> 380
        cash + 95 * 106 + 380 * 27 + 454 * 22,
        cash + 95 * 108 + 380 * 26.5 + 454 * 22.5,
    ]
    # D[6]: Alpha's new run drops AAA (sell all 95) and ranks DDD first:
    # 9.5% of 101,389.4295 = 9,631.996 -> 209 DDD at 46.
    assert expected[6] == pytest.approx(101389.4295, abs=1e-9) and 9631.996 // 46 == 209
    cash += 95 * 107 * SELL - 209 * 44 * BUY  # fills at D[7]
    assert cash == pytest.approx(71803.749, abs=1e-9)
    expected += [
        cash + 380 * 27.5 + 454 * 23 + 209 * 44,
        cash + 380 * 28 + 454 * 22 + 209 * 47,
        cash + 380 * 28.5 + 454 * 24 + 209 * 48,
    ]
    assert expected[-1] == pytest.approx(103561.749, abs=1e-9)
    assert values(result) == pytest.approx(expected, abs=1e-9)
    assert result.holdings == {"BBB": 380.0, "CCC": 454.0, "DDD": 209.0}
    assert result.ranks == {"DDD": 1, "CCC": 1, "BBB": 2}
    assert result.rejected == []


def test_an_entry_the_turnover_cap_would_cut_waits_a_session() -> None:
    """Three names at 9.5% is 28.5% of NAV in one session against a 20% cap: the third enters
    at the next session, at its full size."""
    result = screen_rules([run("Alpha", D[0], ["AAA", "BBB", "CCC"])])
    cash = CAPITAL - 95 * 102 * BUY - 190 * 51 * BUY
    nav1 = cash + 95 * 102 + 190 * 51
    assert values(result)[1] == pytest.approx(nav1, abs=1e-9)
    ccc = (0.095 * nav1) // 20.5  # decided at D[1], fills at D[2]
    assert ccc == 463
    assert values(result)[2] == pytest.approx(
        cash - ccc * 21 * BUY + 95 * 104 + 190 * 52 + ccc * 21, abs=1e-9
    )
    assert result.holdings["CCC"] == ccc


def test_a_holding_leaves_below_exit_rank_and_stays_inside_the_band() -> None:
    """Rank 3 against top 2 / exit 3: held, not sold, not bought anew. Rank 4: sold."""
    first = run("Alpha", D[0], ["AAA", "BBB"], unranked=["CCC", "DDD"])
    in_band = run("Alpha", D[2], ["CCC", "DDD", "AAA", "BBB"])  # AAA 3rd, BBB 4th
    result = screen_rules([first, in_band], top_n=2, exit_rank=3)
    assert set(result.holdings) == {"AAA", "CCC", "DDD"}  # BBB (4th) sold; AAA (3rd) kept
    # top_n 2 asks for 47.5% a name; the mandate's 15% single-name limit cuts every entry to
    # just under 15% of NAV at its reference close: AAA at D[0], 100,000 × 0.15 / 100.
    assert result.holdings["AAA"] in (149.0, 150.0)
    # ... and the 20% turnover cap lets one such entry through a session: AAA at D[0], BBB at
    # D[1] (fills D[2]), so BBB is bought before it is sold.
    assert result.first_fill == D[1]


def test_unranked_runs_are_not_followed_by_the_rules_book() -> None:
    result = screen_rules([run("Alpha", D[0], None, unranked=["AAA", "BBB"])])
    assert values(result) == [CAPITAL] * len(D) and result.holdings == {}
    assert result.sessions_unranked == len(D) and result.uses == {}


# --- the fund's fill rules -----------------------------------------------------------------------


def test_commission_and_slippage_are_the_mandates() -> None:
    limits = default_limits().model_copy(update={"slippage_bps": 10.0, "commission_per_order": 2.0})
    mandate = MANDATE.model_copy(update={"limits": limits})
    book = prices()
    decide = shadow.equal_weight(D[:3], book, limits.cash_floor, rebalance_day=1)
    result = shadow.simulate(
        D[:3], CAPITAL, [run("Alpha", D[0], ["AAA"])], book, mandate, decide=decide
    )
    # 95% of 100,000 at 100 = 950 AAA; fills at 102 × 1.001 plus $2
    cash = CAPITAL - 950 * 102 * 1.001 - 2
    assert values(result) == pytest.approx([CAPITAL, cash + 950 * 102, cash + 950 * 104], abs=1e-9)


def test_a_name_with_no_close_at_the_fill_is_rejected_not_filled() -> None:
    book = prices({"EEE": [10.0]})  # trades at D[0] only
    decide = shadow.equal_weight(D[:3], book, 0.05, rebalance_day=1)
    runs = [run("Alpha", D[0], ["AAA", "EEE"])]
    result = shadow.simulate(D[:3], CAPITAL, runs, book, MANDATE, decide=decide)
    assert "EEE" not in result.holdings and result.holdings["AAA"] == 475
    assert result.rejected == [(D[1], "EEE", f"no close on {D[1]}")]


def test_after_close_is_still_that_session() -> None:
    assert RUNS[0].run_date == D[0] and after_close(D[0]).tzinfo is UTC
