"""The review triggers and the regime figures (WT-66 steps 1, 2), as pure functions: each fires
on its planted case and not otherwise. The same triggers on a fund's own rows are in
`test_review_due.py`."""

import math
import statistics
from datetime import date, timedelta

import pytest

from glint.agents import triggers as tr
from glint.contracts.config import load_agents
from glint.contracts.enums import ReviewTriggerKind

D0 = date(2026, 12, 1)


def days(n: int) -> date:
    return D0 + timedelta(days=n)


# --- Thresholds ----------------------------------------------------------------------------------


def test_the_configured_thresholds_are_all_set() -> None:
    t = tr.thresholds(load_agents().reviews)
    assert (t.every_days, t.move_sigma, t.move_sessions) == (7, 2.0, 60)  # the brief's start
    assert t.regime.trend_sessions == 200 and t.regime.volatility_sessions == 20


def test_a_null_threshold_is_refused_by_name() -> None:
    cfg = load_agents().reviews
    unset = cfg.model_copy(update={"move_sigma": None, "brake_near": None})
    with pytest.raises(ValueError, match="brake_near, move_sigma"):
        tr.thresholds(unset)
    no_regime = cfg.model_copy(
        update={"regime": cfg.regime.model_copy(update={"trend_sessions": None})}
    )
    with pytest.raises(ValueError, match=r"reviews\.regime.*trend_sessions"):
        tr.thresholds(no_regime)


# --- Scheduled -----------------------------------------------------------------------------------


def test_scheduled_fires_at_every_days_and_not_a_day_before() -> None:
    assert tr.scheduled(D0, days(6), 7, reviewed=True) is None
    due = tr.scheduled(D0, days(7), 7, reviewed=True)
    assert due is not None and due.kind is ReviewTriggerKind.SCHEDULED
    assert due.detail == (
        "Last reviewed 2026-12-01, 7 days before 2026-12-08; a review is due every 7 days."
    )
    never = tr.scheduled(D0, days(9), 7, reviewed=False)
    assert never is not None and never.detail.startswith("Not reviewed since 2026-12-01, 9 days")


# --- New evidence --------------------------------------------------------------------------------


def filing(n: int, form: str = "8-K", items: tuple[str, ...] = ("2.02",)) -> tr.Filing:
    return tr.Filing(f"filing:0000000000-26-{n:06d}", form, items, days(n))


def test_new_evidence_is_every_available_filing_no_look_has_read() -> None:
    filings = [filing(-2), filing(0), filing(3), filing(5, "10-Q", ()), filing(6)]
    none_seen: frozenset[str] = frozenset()
    # Before the position was decided: part of the world that decision was made in. After the
    # session: not available yet.
    found = tr.new_evidence(filings, D0, days(5), none_seen)
    assert found is not None and found.kind is ReviewTriggerKind.NEW_EVIDENCE
    assert found.detail == (
        "3 filings not yet reviewed: 8-K (2.02) available from 2026-12-01; 8-K (2.02) available"
        " from 2026-12-04; 10-Q available from 2026-12-06."
    )
    # What a review was shown, or a decision's digest carried, is never new again.
    seen = frozenset({filing(0).id, filing(3).id})
    left = tr.new_evidence(filings, D0, days(5), seen)
    assert left is not None
    assert left.detail == "1 filing not yet reviewed: 10-Q available from 2026-12-06."
    assert tr.new_evidence(filings, D0, days(5), seen | {filing(5).id}) is None
    assert tr.new_evidence([filing(-1)], D0, days(5), none_seen) is None


def test_a_filing_the_download_held_late_is_still_shown_once() -> None:
    # Available from day 2, but the fund's SEC download only held it after the day-4 review.
    # A rule on dates ("after the last look") would skip it for good; by id it is still unread.
    late = filing(2)
    assert tr.new_filings([late], D0, days(9), frozenset()) == [late]
    assert tr.new_filings([late], D0, days(9), frozenset({late.id})) == []


# --- Price move ----------------------------------------------------------------------------------


def series(values: list[float | None]) -> list[tr.DailyReturn]:
    return [tr.DailyReturn(days(i), v) for i, v in enumerate(values)]


QUIET = [0.01, -0.01] * 30  # 60 returns; sample standard deviation just over 1%


def test_a_move_beyond_sigma_fires_and_one_inside_it_does_not() -> None:
    sd = statistics.stdev(QUIET)
    big, small = 2.2 * sd, 1.9 * sd
    fired = tr.price_move(series([*QUIET, -big]), days(59), days(60), sigma=2.0, window=60)
    assert fired.trigger is not None and fired.trigger.kind is ReviewTriggerKind.PRICE_MOVE
    assert fired.trigger.detail == (
        "The close moved −2.2% on 2027-01-30: 2.20 standard deviations of the 60 daily returns"
        " before it (1.0% a day), beyond 2.00."
    )
    assert tr.price_move(series([*QUIET, small]), days(59), days(60), 2.0, 60) == tr.Move(None, 0)
    # Exactly at the threshold is not beyond it.
    assert tr.price_move(series([*QUIET, 2.0 * sd]), days(59), days(60), 2.0, 60).trigger is None


def test_a_move_is_judged_only_after_the_last_look_and_through_the_session() -> None:
    sd = statistics.stdev(QUIET)
    rets = series([*QUIET, 3 * sd, 0.001, 0.001])
    # The big move is at day 60. A look at day 60 already saw it; a session at day 59 hasn't.
    assert tr.price_move(rets, days(60), days(62), 2.0, 60).trigger is None
    assert tr.price_move(rets, days(58), days(59), 2.0, 60).trigger is None
    assert tr.price_move(rets, days(59), days(62), 2.0, 60).trigger is not None


def test_the_yardstick_is_the_returns_before_the_move_not_the_move_itself() -> None:
    # One huge return would stretch a deviation that included it; before it the series is quiet.
    sd = statistics.stdev(QUIET)
    fired = tr.price_move(series([*QUIET, 0.5]), days(59), days(60), 2.0, 60)
    assert fired.trigger is not None
    assert f"({sd * 100:.1f}% a day)" in fired.trigger.detail


def test_a_move_that_cannot_be_judged_never_fires_and_is_counted() -> None:
    short = tr.price_move(series([*QUIET[:59], 0.5]), days(58), days(59), 2.0, 60)
    assert short == tr.Move(None, 1)  # 59 returns before it, 60 needed
    gap = tr.price_move(series([*QUIET[:30], None, *QUIET[31:], 0.5]), days(59), days(60), 2.0, 60)
    assert gap == tr.Move(None, 1)  # a missing close inside the window
    missing = tr.price_move(series([*QUIET, None]), days(59), days(60), 2.0, 60)
    assert missing == tr.Move(None, 1)  # no close on the day itself
    flat = tr.price_move(series([*[0.0] * 60, 0.5]), days(59), days(60), 2.0, 60)
    assert flat == tr.Move(None, 1)  # no variation to measure against


# --- Exit trigger near ----------------------------------------------------------------------------

STOP = "a stop-loss at −15.0% since the fill"


def test_the_gap_to_each_kind_of_exit_trigger() -> None:
    assert tr.exit_trigger_gap("stop_loss", -0.15, -0.12, None) == pytest.approx(0.03)
    assert tr.exit_trigger_gap("stop_loss", -0.15, -0.16, None) == pytest.approx(-0.01)
    assert tr.exit_trigger_gap("take_profit", 0.25, 0.21, None) == pytest.approx(0.04)
    assert tr.exit_trigger_gap("lag_spy", -0.10, -0.05, 0.02) == pytest.approx(0.03)
    assert tr.exit_trigger_gap("lag_spy", -0.10, -0.05, None) is None  # no SPY figure: no guess
    assert tr.exit_trigger_gap("anything_else", -0.10, -0.05, 0.0) is None


def test_levels() -> None:
    assert [tr.level(g, 0.05) for g in (0.06, 0.05, 0.01, 0.0, -0.2)] == [0, 1, 1, 2, 2]
    assert tr.level(None, 0.05) == tr.FAR and tr.level(math.nan, 0.05) == tr.FAR


def test_an_exit_trigger_fires_on_coming_near_and_not_while_it_stays_near() -> None:
    came_near = tr.Watch(STOP, then=0.09, since=((days(1), 0.07), (days(2), 0.04)))
    found = tr.exit_trigger_near([came_near], 0.05)
    assert found is not None and found.kind is ReviewTriggerKind.EXIT_TRIGGER_NEAR
    assert found.detail == (
        "A stop-loss at −15.0% since the fill was 4.0% of return from firing at the 2026-12-03"
        " close, within 5.0%."
    )
    far = tr.Watch(STOP, then=0.09, since=((days(1), 0.07), (days(2), 0.051)))
    assert tr.exit_trigger_near([far], 0.05) is None
    # Near at the last look and still near: that look already knew. No review every session.
    still = tr.Watch(STOP, then=0.04, since=((days(1), 0.03), (days(2), 0.02)))
    assert tr.exit_trigger_near([still], 0.05) is None


def test_an_exit_trigger_that_fires_is_news_even_from_near() -> None:
    fired = tr.Watch(STOP, then=0.04, since=((days(1), 0.01), (days(2), -0.02), (days(3), 0.03)))
    found = tr.exit_trigger_near([fired], 0.05)
    # It recovered by day 3; the close on day 2 still reached it.
    assert found is not None
    assert found.detail == "A stop-loss at −15.0% since the fill fired at the 2026-12-03 close."
    already = tr.Watch(STOP, then=-0.01, since=((days(1), -0.05),))
    assert tr.exit_trigger_near([already], 0.05) is None
    # The day named is the first close that reached it, not the lowest one after.
    deeper = tr.Watch(STOP, then=0.04, since=((days(1), -0.01), (days(2), -0.09)))
    found = tr.exit_trigger_near([deeper], 0.05)
    assert found is not None and found.detail.endswith("fired at the 2026-12-02 close.")


def test_a_holding_not_filled_at_the_last_look_starts_far() -> None:
    new = tr.Watch(STOP, then=None, since=((days(1), None), (days(2), 0.03)))
    assert tr.exit_trigger_near([new], 0.05) is not None
    no_figures = tr.Watch(STOP, then=None, since=((days(1), None),))
    assert tr.exit_trigger_near([no_figures], 0.05) is None


# --- Brake near ----------------------------------------------------------------------------------


def test_the_brake_fires_on_coming_near_and_on_being_reached() -> None:
    assert tr.brake_near(-0.11, -0.05, brake=-0.15, near=0.03) is None  # 4 points away
    near = tr.brake_near(-0.125, -0.05, brake=-0.15, near=0.03)
    assert near is not None and near.kind is ReviewTriggerKind.BRAKE_NEAR
    assert near.detail == (
        "The fund is −12.5% from its peak, within 3.0% of the drawdown brake (−15.0%)."
    )
    assert tr.brake_near(-0.13, -0.125, brake=-0.15, near=0.03) is None  # near then, near now
    reached = tr.brake_near(-0.15, -0.13, brake=-0.15, near=0.03)
    assert reached is not None and "at or past the drawdown brake" in reached.detail
    assert tr.brake_near(-0.2, -0.16, brake=-0.15, near=0.03) is None  # past then, past now
    first = tr.brake_near(-0.14, None, brake=-0.15, near=0.03)
    assert first is not None  # no snapshot at the last look: far, so near is news


# --- Order and the cap ----------------------------------------------------------------------------


def due(ticker: str, weight: float, last: int, *kinds: ReviewTriggerKind) -> tr.Due:
    return tr.Due(
        ticker=ticker,
        cik=ticker,
        weight=weight,
        last_look=days(last),
        reviewed=True,
        triggers=tuple(tr.ReviewTrigger(kind=k, detail="planted") for k in kinds),
    )


S, E, M = (
    ReviewTriggerKind.SCHEDULED,
    ReviewTriggerKind.NEW_EVIDENCE,
    ReviewTriggerKind.PRICE_MOVE,
)


def test_triggered_names_come_first_and_names_with_no_trigger_cost_nothing() -> None:
    names = [
        due("OLD", 0.02, 0, S),
        due("QUIET", 0.09, 5),
        due("SMALL", 0.03, 6, E),
        due("BIG", 0.08, 6, S, M),
        due("OLDER", 0.01, -3, S),
    ]
    assert [d.ticker for d in tr.in_order(names)] == ["BIG", "SMALL", "OLDER", "OLD"]
    run, left = tr.within_cap(names, done=0, cap=3)
    assert [d.ticker for d in run] == ["BIG", "SMALL", "OLDER"]
    assert [d.ticker for d in left] == ["OLD"]
    # Reviews already run this session count against the cap.
    run, left = tr.within_cap(names, done=2, cap=3)
    assert [d.ticker for d in run] == ["BIG"] and len(left) == 3
    assert tr.within_cap(names, done=5, cap=3)[0] == []


# --- Regime --------------------------------------------------------------------------------------

WINDOWS = tr.RegimeWindows(
    trend_sessions=5,
    volatility_sessions=3,
    volatility_history_sessions=10,
    volatility_min_history_sessions=4,
)


def closes(values: list[float]) -> list[tuple[date, float]]:
    return [(days(i), v) for i, v in enumerate(values)]


def test_regime_figures_by_hand() -> None:
    values = [100, 101, 99, 102, 100, 103, 101, 104, 102, 106]
    r = tr.regime(closes([float(v) for v in values]), WINDOWS)
    assert r.session == days(9) and r.close == 106
    assert r.trend_average == pytest.approx((103 + 101 + 104 + 102 + 106) / 5)
    assert r.trend_gap == pytest.approx(106 / 103.2 - 1)
    rets = [values[i] / values[i - 1] - 1 for i in range(1, 10)]
    by_hand = [statistics.stdev(rets[i - 2 : i + 1]) * math.sqrt(252) for i in range(2, 9)]
    assert r.volatility == pytest.approx(by_hand[-1])
    # Seven sessions have three returns behind them: the percentile is among those seven.
    assert r.readings == 7
    assert r.percentile == pytest.approx(sum(v <= by_hand[-1] for v in by_hand) / 7)
    assert r.percentile_reason == (
        "taken among the 7 sessions' readings the build holds, not the 10 asked for"
    )
    assert r.trend_reason is None and r.volatility_reason is None


def test_regime_takes_only_the_asked_history_when_the_build_has_more() -> None:
    values = [100.0 + (i % 7) * (1 if i % 2 else -1) for i in range(40)]
    r = tr.regime(closes(values), WINDOWS)
    assert r.readings == 10 and r.percentile_reason is None
    assert r.percentile is not None and 0 < r.percentile <= 1  # today's reading counts itself


def test_regime_figures_are_missing_with_their_reasons_never_guessed() -> None:
    few = tr.regime(closes([100.0, 101.0, 102.0]), WINDOWS)
    assert few.trend_average is None and few.trend_gap is None
    assert few.trend_reason == "the build holds 3 benchmark sessions; the average needs 5"
    assert few.volatility is None and few.percentile is None
    assert few.volatility_reason == "the build holds 3 benchmark sessions; one reading needs 4"
    some = tr.regime(closes([100.0, 101.0, 99.0, 102.0, 100.0, 103.0]), WINDOWS)
    assert some.volatility is not None and some.percentile is None and some.readings == 3
    assert some.percentile_reason == (
        "the build holds 3 sessions' readings; a percentile needs at least 4"
    )
    none = tr.regime([], WINDOWS)
    assert none.close is None and none.trend_reason == "the build has no benchmark closes"
