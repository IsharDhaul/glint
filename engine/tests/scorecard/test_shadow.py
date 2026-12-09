"""Shadow books (WT-63 step 2): the no-look-ahead rule, and hand-computed books to 1e-9.

Every expected number below is arithmetic on the fixture's closes (tests/scorecard/helpers.py),
written out by hand, never taken from the code under test. Buys fill at close × 1.0005 and
sells at close × 0.9995 (the default mandate's 5 bps), one session after they are placed.
"""

from datetime import UTC, date, datetime, timedelta, timezone

import pytest

from glint.contracts.enums import OrderSide, Sector
from glint.contracts.fund import Mandate
from glint.fund.mandate import default_limits
from glint.fund.prices import Split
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
    # a run was new at D[0], D[2] and D[6]: the other seven sessions carried one forward
    assert result.sessions_carried == 7


# --- screen-only rules ---------------------------------------------------------------------------


def test_screen_rules_book_matches_the_hand_computation() -> None:
    result = screen_rules(RUNS)  # top 10 enter at 0.95 / 10 = 9.5% each
    # D[0]: AAA (rank 1): 9.5% of 100,000 at 100 -> 95 shares. BBB (rank 2) is sized on the book
    # that already holds that order: NAV 100,000 − 95 × 100 × 0.0005 = 99,995.25, 9.5% of it is
    # 9,499.55 -> 189 BBB at 50 (not 190).
    assert (0.095 * 100_000) // 100 == 95 and (0.095 * 99_995.25) // 50 == 189
    cash = CAPITAL - 95 * 102 * BUY - 189 * 51 * BUY  # fills at D[1]
    assert cash == pytest.approx(80661.3355, abs=1e-9)
    expected = [CAPITAL, cash + 95 * 102 + 189 * 51, cash + 95 * 104 + 189 * 52]
    # D[2]: Beta's run ranks CCC first. 9.5% of 100,369.3355 = 9,535.09 -> 454 CCC at 21.
    assert expected[2] == pytest.approx(100369.3355, abs=1e-9) and 9535.09 // 21 == 454
    cash -= 454 * 21.5 * BUY  # fills at D[3]
    expected += [
        cash + 95 * 103 + 189 * 50 + 454 * 21.5,
        cash + 95 * 105 + 378 * 26 + 454 * 22,  # BBB split: 189 -> 378
        cash + 95 * 106 + 378 * 27 + 454 * 22,
        cash + 95 * 108 + 378 * 26.5 + 454 * 22.5,
    ]
    # D[6]: Alpha's new run drops AAA (sell all 95) and ranks DDD first. DDD is sized on the
    # book after that sale: 101,387.455 − 95 × 108 × 0.0005 = 101,382.325, 9.5% of it is
    # 9,631.32 -> 209 DDD at 46.
    assert expected[6] == pytest.approx(101387.455, abs=1e-9) and 9631.32 // 46 == 209
    cash += 95 * 107 * SELL - 209 * 44 * BUY  # fills at D[7]
    assert cash == pytest.approx(71854.7745, abs=1e-9)
    expected += [
        cash + 378 * 27.5 + 454 * 23 + 209 * 44,
        cash + 378 * 28 + 454 * 22 + 209 * 47,
        cash + 378 * 28.5 + 454 * 24 + 209 * 48,
    ]
    assert expected[-1] == pytest.approx(103555.7745, abs=1e-9)
    assert values(result) == pytest.approx(expected, abs=1e-9)
    assert result.holdings == {"BBB": 378.0, "CCC": 454.0, "DDD": 209.0}
    assert result.ranks == {"DDD": 1, "CCC": 1, "BBB": 2}
    assert result.entry_ranks == {"AAA": 1, "BBB": 2, "CCC": 1, "DDD": 1}
    assert result.rejected == []


def test_an_entry_the_turnover_cap_would_cut_waits_a_session() -> None:
    """Three names at 9.5% is 28.5% of NAV in one session against a 20% cap: the third enters
    at the next session, at its full size."""
    result = screen_rules([run("Alpha", D[0], ["AAA", "BBB", "CCC"])])
    cash = CAPITAL - 95 * 102 * BUY - 189 * 51 * BUY
    nav1 = cash + 95 * 102 + 189 * 51
    assert values(result)[1] == pytest.approx(nav1, abs=1e-9)
    ccc = (0.095 * nav1) // 20.5  # decided at D[1], fills at D[2]
    assert ccc == 463
    assert values(result)[2] == pytest.approx(
        cash - ccc * 21 * BUY + 95 * 104 + 189 * 52 + ccc * 21, abs=1e-9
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


# --- review fixes: the mandate holds across a session's orders; the broker's submit rules --------


def test_entries_in_one_session_are_checked_against_each_other() -> None:
    """Five Technology names ranked 1-5 at 9.5% each. Checked one by one against the book at
    the close, a fourth would take Technology to 38% against the mandate's 35%. Each entry is
    checked against a book that already holds the session's earlier orders, so the sector never
    passes its limit and cash never falls under its floor."""
    names = ["T1", "T2", "T3", "T4", "T5"]
    flat = {t: [100.0] * 10 for t in names}
    book = prices(flat, sectors=dict.fromkeys(names, Sector.TECHNOLOGY))
    decide = shadow.screen_rules(book, MANDATE, 10, 20)
    runs = [run("Alpha", D[0], names)]
    result = shadow.simulate(D, CAPITAL, runs, book, MANDATE, decide=decide, ranked_only=True)
    technology = sum(q * 100.0 for q in result.holdings.values()) / values(result)[-1]
    assert technology <= MANDATE.limits.sector_max
    assert result.cash / values(result)[-1] >= MANDATE.limits.cash_floor
    assert len(result.holdings) == 4 and result.rejected == []
    # three full entries (9.5% each) and a fourth cut to what the sector limit leaves
    sizes = sorted(q * 100.0 / values(result)[-1] for q in result.holdings.values())
    assert sizes[1:] == pytest.approx([0.095] * 3, abs=2e-3) and sizes[0] < 0.07


def test_a_trim_after_a_split_sells_whole_shares() -> None:
    """959 shares become 1,438.5 after a 3-for-2 split. The February rebalance wants 719: the
    book sells 719 whole shares (the broker rounds a partial sale down), never 719.5."""
    closes: dict[str, list[float]] = {"SSS": [100, 100, 100, 100, 66, 66, 66, 66, 66, 66]}
    book = prices(closes, splits={"SSS": [Split(D[4], 2.0, 3.0)]})
    limits_ = default_limits().model_copy(update={"slippage_bps": 0.0})
    mandate = MANDATE.model_copy(update={"limits": limits_})
    decide = shadow.equal_weight(D, book, 0.05, rebalance_day=1)
    first = run("Alpha", D[0], ["SSS"])
    second = run("Beta", D[2], ["AAA"])  # a second name from February: SSS halves its weight
    result = shadow.simulate(D, CAPITAL, [first, second], book, mandate, decide=decide)
    assert result.rejected == []
    # D[0]: 95% of 100,000 at 100 = 950 SSS, filled at D[1] (no slippage): cash 5,000.
    # D[4]: 950 × 3/2 = 1,425 shares at 66. D[5], 2 Feb: value 5,000 + 1,425 × 66 = 99,050;
    # two names at 47.5% = 47,048.75 each -> 712 SSS at 66. Sell 1,425 − 712 = 713 whole shares.
    assert (47048.75 // 66, 1425 - 712) == (712, 713)
    assert result.holdings["SSS"] == 712.0


def test_orders_follow_the_brokers_submit_rules() -> None:
    orders: list[shadow.Order] = []
    out = ShadowResult()
    book = prices({"EEE": [10.0]})  # EEE has no close after D[0]

    def place(ticker: str, side: OrderSide, quantity: float, held: float) -> float:
        return shadow._place(  # pyright: ignore[reportPrivateUsage]
            orders, out, D[1], book, ticker=ticker, side=side, quantity=quantity, held=held
        )

    assert place("AAA", OrderSide.BUY, 10.7, 0.0) == 10.0  # whole shares, rounded down
    assert place("AAA", OrderSide.BUY, 0.9, 0.0) == 0.0  # under one share: no order
    assert place("AAA", OrderSide.SELL, 719.5, 1438.5) == 719.0  # a partial sale: whole shares
    assert place("AAA", OrderSide.SELL, 0.5, 1438.5) == 0.0  # a half-share trim: no order
    assert (
        place("AAA", OrderSide.SELL, 1438.5, 1438.5) == 1438.5
    )  # the whole position, fraction too
    assert place("EEE", OrderSide.SELL, 5.0, 5.0) == 0.0  # stopped trading: can't be traded
    assert [(o.ticker, o.side, o.quantity) for o in orders] == [
        ("AAA", OrderSide.BUY, 10.0), ("AAA", OrderSide.SELL, 719.0), ("AAA", OrderSide.SELL, 1438.5),
    ]  # fmt: skip
    assert out.rejected == [(D[1], "EEE", f"no close on {D[1]}: it can't be traded")]


def test_a_split_between_placing_and_filling_scales_the_order() -> None:
    """BBB splits 2-for-1 at the open of D[4]. A buy of 100 placed after D[3] fills as 200 at
    D[4]'s post-split close; a partial sale of 30 of 100 held fills as 60 of 200."""
    book = prices()
    out = ShadowResult()
    st = shadow._State(cash=CAPITAL, qty={}, peak=CAPITAL)  # pyright: ignore[reportPrivateUsage]
    buy = [shadow.Order("BBB", OrderSide.BUY, 100.0, D[3])]
    shadow._settle(st, buy, D[4], prices=book, mandate=MANDATE, out=out)  # pyright: ignore[reportPrivateUsage]
    assert st.qty == {"BBB": 200.0}
    assert st.cash == pytest.approx(CAPITAL - 200 * 26 * BUY, abs=1e-9)

    st = shadow._State(cash=0.0, qty={"BBB": 200.0}, peak=CAPITAL)  # pyright: ignore[reportPrivateUsage]
    sell = [shadow.Order("BBB", OrderSide.SELL, 30.0, D[3])]  # 30 of the 100 held before it
    shadow._settle(st, sell, D[4], prices=book, mandate=MANDATE, out=out)  # pyright: ignore[reportPrivateUsage]
    assert st.qty == {"BBB": 140.0} and st.cash == pytest.approx(60 * 26 * SELL, abs=1e-9)
    assert out.rejected == []


def test_the_rules_book_never_trades_a_name_with_no_close_that_session() -> None:
    """EEE stops trading after D[0]. Ranked first from D[1], it is never bought; held, it is
    never sold (the broker refuses a name that has stopped trading) and the refusal is kept."""
    book = prices({"EEE": [10.0]}, sectors={"EEE": Sector.MATERIALS})
    decide = shadow.screen_rules(book, MANDATE, 10, 20)
    runs = [run("Alpha", D[1], ["EEE", "AAA"])]
    result = shadow.simulate(D, CAPITAL, runs, book, MANDATE, decide=decide, ranked_only=True)
    assert set(result.holdings) == {"AAA"}
    held_then_dropped = [run("Alpha", D[0], ["EEE", "AAA"]), run("Alpha", D[3], ["AAA"])]
    decide = shadow.screen_rules(book, MANDATE, 10, 20)
    result = shadow.simulate(
        D, CAPITAL, held_then_dropped, book, MANDATE, decide=decide, ranked_only=True
    )
    # the buy placed after D[0] has no close to fill at on D[1]: rejected, so it is never held
    assert "EEE" not in result.holdings
    assert (D[1], "EEE", f"no close on {D[1]}") in result.rejected


def test_runs_with_and_without_a_time_zone_sort_together() -> None:
    """A stamp without a zone is read as UTC, as the app writes them: mixing the two is not an
    error, and the later one wins."""
    aware = run("Alpha", D[0], ["AAA"])
    naive = run("Alpha", D[1], ["BBB"], at=datetime(2026, 1, 27, 22, 0))  # noqa: DTZ001
    assert naive.run_date == D[1]
    assert shadow.usable_runs([naive, aware], D[0]) == [aware]
    assert shadow.usable_runs([aware, naive], D[2]) == [naive]
