"""The scorecard end to end on a replayed fund (WT-63): books, notices at their thresholds,
null reasons, process metrics, calibration, a read-only connection and owner scoping."""

import hashlib
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any, cast

import pytest

from glint.contracts.config import load_scorecard
from glint.contracts.enums import OrderSide, ScorecardBookId, ScorecardNoticeCode
from glint.contracts.fund import Scorecard, ScorecardBook, ScorecardSettings
from glint.fund import store
from glint.fund.replay import ScenarioOrder
from glint.scorecard import read
from glint.scorecard.build import CONVICTION_LABEL, calibration, scorecard
from glint.scorecard.read import DebateRow, Matured
from tests.scorecard.helpers import CAPITAL, RUNS, D, fund, plant_debate, prices, run, store_runs

BUY = 1.0005
CFG = load_scorecard().scorecard


def settings(**changes: Any) -> ScorecardSettings:
    return ScorecardSettings.model_validate({**CFG.model_dump(), **changes})


def card_for(path: Path, owner: str, cfg: ScorecardSettings = CFG) -> Scorecard:
    con = read.read_only(path)
    try:
        f = store.current(con, owner)
        assert f is not None
        return scorecard(con, owner, f, prices(), cfg)
    finally:
        con.close()


def by_id(card: Scorecard) -> dict[ScorecardBookId, ScorecardBook]:
    return {b.id: b for b in card.books}


def codes(card: Scorecard) -> list[tuple[ScorecardNoticeCode, ScorecardBookId | None]]:
    return [(n.code, n.book) for n in card.notices]


@pytest.fixture
def replayed(tmp_path: Path) -> tuple[Path, str]:
    con, owner, path = fund(tmp_path, prices())
    store_runs(con, owner, RUNS)
    con.close()
    return path, owner


# --- books ---------------------------------------------------------------------------------------


def test_books_match_the_hand_computed_returns(replayed: tuple[Path, str]) -> None:
    """The replay scenario (two screens, a split, a month boundary) through the scorecard: the
    final values are the ones tests/scorecard/test_shadow.py derives step by step."""
    card = card_for(*replayed)
    b = by_id(card)
    assert card.sessions == 10 and card.days == 11 and card.session == D[9]
    # the fund: 100 AAA bought after D[0], filled at 102 × 1.0005, marked at 112
    fund_last = CAPITAL - 100 * 102 * BUY + 100 * 112
    assert b[ScorecardBookId.FUND].total_return.value == pytest.approx(
        fund_last / CAPITAL - 1, abs=1e-9
    )
    assert b[ScorecardBookId.SPY].total_return.value == pytest.approx(416 / 400 - 1, abs=1e-9)
    ew, rules = b[ScorecardBookId.EQUAL_WEIGHT_SCREEN], b[ScorecardBookId.SCREEN_RULES]
    assert ew.total_return.value == pytest.approx(110629.377 / CAPITAL - 1, abs=1e-9)
    assert rules.total_return.value == pytest.approx(103555.7745 / CAPITAL - 1, abs=1e-9)
    assert ew.excess_return_vs_spy.value == pytest.approx(0.10629377 - 0.04, abs=1e-9)
    assert [p.value for p in ew.points][5] == pytest.approx(104701.55, abs=1e-9)
    assert [b.shadow for b in card.books] == [False, True, True, True]
    assert (ew.start, rules.start) == (D[1], D[1])
    assert {h.ticker: h.rank for h in rules.holdings} == {"BBB": 2, "CCC": 1, "DDD": 1}
    weights = {h.ticker: h.weight for h in ew.holdings}
    assert weights["AAA"] == pytest.approx(312 * 112 / 110629.377, abs=1e-9)
    # weekly turnover: gross traded ÷ mean value, per five sessions (ten sessions = two weeks)
    mean_nav = sum(p.value for p in b[ScorecardBookId.FUND].points) / 10
    assert b[ScorecardBookId.FUND].weekly_turnover.value == pytest.approx(
        100 * 102 * BUY / mean_nav / 2, abs=1e-9
    )
    assert b[ScorecardBookId.SPY].weekly_turnover.value == 0.0
    assert card.price_return_only is True


def test_runs_followed_and_carried_forward_are_reported(replayed: tuple[Path, str]) -> None:
    card = card_for(*replayed)
    ew = by_id(card)[ScorecardBookId.EQUAL_WEIGHT_SCREEN]
    assert [(u.screen_name, u.first_session, u.last_session, u.carried_forward, u.ranked)
            for u in ew.runs] == [
        ("Alpha", D[0], D[5], 5, True), ("Beta", D[2], D[9], 7, True), ("Alpha", D[6], D[9], 3, True),
    ]  # fmt: skip
    notice = next(n for n in card.notices if n.code is ScorecardNoticeCode.CARRIED_FORWARD)
    assert "7 sessions had no new screen run" in notice.message  # of ten; new at D[0], D[2], D[6]
    assert (ScorecardNoticeCode.SHADOW_BOOKS, None) in codes(card)
    assert "not backtests" in card.notices[0].message


def test_a_run_dated_after_a_session_never_reaches_the_scorecard(tmp_path: Path) -> None:
    """End to end: with a run dated the day after the last session stored in user.sqlite, every
    book is exactly the book without it, and the run is not among the runs followed."""
    con, owner, path = fund(tmp_path, prices())
    store_runs(con, owner, RUNS[:2])
    before = card_for(path, owner)
    later = run("Gamma", D[9], ["DDD"], at=datetime.fromisoformat("2026-02-07T00:30:00+00:00"))
    store_runs(con, owner, [later])
    con.close()
    after = card_for(path, owner)
    assert [b.points for b in after.books] == [b.points for b in before.books]
    assert all(u.screen_name != "Gamma" for b in after.books for u in b.runs)
    # and a run dated D[6] is first used at D[6]: the books agree through D[6]
    con = sqlite3.connect(path)
    store_runs(con, owner, [RUNS[2]])
    con.commit()
    con.close()
    with_d6 = by_id(card_for(path, owner))[ScorecardBookId.EQUAL_WEIGHT_SCREEN]
    without = by_id(before)[ScorecardBookId.EQUAL_WEIGHT_SCREEN]
    assert with_d6.points[:7] == without.points[:7]
    assert next(u for u in with_d6.runs if u.run_at.day == 3).first_session == D[6]


# --- nothing is filled in ------------------------------------------------------------------------


def score_values(node: Any) -> list[dict[str, Any]]:
    if isinstance(node, dict):
        found = cast("dict[str, Any]", node)
        mine = [found] if {"value", "unit", "definition", "note"} <= found.keys() else []
        return mine + [v for child in found.values() for v in score_values(child)]
    if isinstance(node, list):
        return [v for child in cast("list[Any]", node) for v in score_values(child)]
    return []


def test_every_figure_is_a_value_or_a_null_with_a_reason(tmp_path: Path) -> None:
    con, owner, path = fund(tmp_path, prices(), orders=[], end=D[0])  # one session, no runs
    con.close()
    card = card_for(path, owner)
    found = score_values(card.model_dump(mode="json"))
    assert len(found) >= 4 * 8 + 5
    for v in found:
        assert v["definition"]
        assert v["value"] is not None or (v["note"]["code"] and v["note"]["message"]), v
    b = by_id(card)
    assert b[ScorecardBookId.FUND].total_return.value is None
    assert b[ScorecardBookId.FUND].total_return.note.code.value == "INSUFFICIENT_HISTORY"  # type: ignore[union-attr]
    for shadow_id in (ScorecardBookId.EQUAL_WEIGHT_SCREEN, ScorecardBookId.SCREEN_RULES):
        note = b[shadow_id].total_return.note
        assert note is not None and note.code.value == "MISSING_INPUT"
        assert "No saved-screen run" in note.message
        assert b[shadow_id].start is None and b[shadow_id].holdings == []
    p = card.process
    assert p.cost_per_decision.value is None and p.average_holding_sessions.value is None
    assert p.withheld_turn_rate.value is None and p.debates["approved"] == 0


def test_runs_without_ranks_leave_the_rules_book_empty_and_say_so(tmp_path: Path) -> None:
    con, owner, path = fund(tmp_path, prices())
    store_runs(con, owner, [run("Alpha", D[0], None, unranked=["AAA", "BBB"])])
    con.close()
    card = card_for(path, owner)
    rules = by_id(card)[ScorecardBookId.SCREEN_RULES]
    assert rules.total_return.value is None and rules.total_return.note is not None
    assert "rank order" in rules.total_return.note.message
    assert (ScorecardNoticeCode.NO_RANKS, ScorecardBookId.SCREEN_RULES) in codes(card)
    ew = by_id(card)[ScorecardBookId.EQUAL_WEIGHT_SCREEN]
    assert ew.total_return.value is not None and ew.runs[0].ranked is False


def test_sessions_before_the_first_run_are_cash_and_noticed(tmp_path: Path) -> None:
    con, owner, path = fund(tmp_path, prices())
    store_runs(con, owner, [run("Alpha", D[3], ["AAA"])])
    con.close()
    card = card_for(path, owner)
    ew = by_id(card)[ScorecardBookId.EQUAL_WEIGHT_SCREEN]
    assert [p.value for p in ew.points[:4]] == [CAPITAL] * 4 and ew.start == D[4]
    notice = next(n for n in card.notices if n.code is ScorecardNoticeCode.NO_SCREEN_RUN)
    assert notice.book is ScorecardBookId.EQUAL_WEIGHT_SCREEN and "3 sessions" in notice.message
    assert "nothing was filled in" in notice.message


# --- notices at their thresholds -----------------------------------------------------------------


def test_no_sharpe_or_sortino_below_min_sessions(replayed: tuple[Path, str]) -> None:
    """Ten sessions are nine daily returns: at min_sessions 10 no ratio, at 9 a Sharpe with its
    standard error (1 / √(9 / 252))."""
    below = card_for(*replayed, settings(min_sessions=10))
    for b in below.books:
        assert b.total_return.value is not None  # returns are still shown
        for v in (b.sharpe, b.sortino, b.sharpe_standard_error):
            assert v.value is None and v.note is not None
            assert v.note.code.value == "INSUFFICIENT_HISTORY" and "at least 10" in v.note.message
    assert (ScorecardNoticeCode.NO_RISK_RATIOS, None) in codes(below)

    at = card_for(*replayed, settings(min_sessions=9))
    assert (ScorecardNoticeCode.NO_RISK_RATIOS, None) not in codes(at)
    for b in at.books:
        assert b.sharpe.value is not None
        assert b.sharpe_standard_error.value == pytest.approx((252 / 9) ** 0.5)
    # volatility keeps the fund's own rule (20 daily returns), whatever min_sessions says
    assert all(b.volatility.value is None for b in at.books)


def test_too_early_until_both_thresholds_are_met(tmp_path: Path) -> None:
    con, owner, path = fund(tmp_path, prices())
    f = store.current(con, owner)
    assert f is not None
    plant_debate(con, owner, f.id, "a", review=(0.10, 0.02))
    con.close()
    met = settings(too_early_matured_decisions=1, too_early_days=11)
    assert (ScorecardNoticeCode.TOO_EARLY, None) not in codes(card_for(path, owner, met))
    for short in (settings(too_early_matured_decisions=2, too_early_days=11),
                  settings(too_early_matured_decisions=1, too_early_days=12)):  # fmt: skip
        card = card_for(path, owner, short)
        notice = next(n for n in card.notices if n.code is ScorecardNoticeCode.TOO_EARLY)
        assert notice.message.startswith("Too early to tell")
        assert "1 matured decision" in notice.message and "11 days" in notice.message
    assert card_for(path, owner).matured_decisions == 1  # config: 20 decisions, 90 days
    assert (ScorecardNoticeCode.TOO_EARLY, None) in codes(card_for(path, owner))


# --- process -------------------------------------------------------------------------------------


def test_process_metrics_from_the_funds_own_rows(tmp_path: Path) -> None:
    orders = [
        ScenarioOrder(after=D[0], ticker="AAA", side=OrderSide.BUY, quantity=100),  # fills D[1]
        ScenarioOrder(after=D[3], ticker="AAA", side=OrderSide.SELL, quantity=100),  # sold D[4]
        ScenarioOrder(after=D[5], ticker="CCC", side=OrderSide.BUY, quantity=50),  # D[6], open
    ]
    con, owner, path = fund(tmp_path, prices(), orders=orders)
    f = store.current(con, owner)
    assert f is not None
    plant_debate(con, owner, f.id, "a", outcome="approve", cost=0.10, month="2026-01")
    plant_debate(
        con, owner, f.id, "b", outcome="resize", cost=0.20, month="2026-01", failed_checks=1
    )
    plant_debate(con, owner, f.id, "c", outcome="reject", cost=0.30, month="2026-02")
    plant_debate(
        con, owner, f.id, "d", outcome="reject", actor="limit_checker", failed_checks=2, cost=0.0
    )
    plant_debate(con, owner, f.id, "e", outcome=None, withheld_turns=1, cost=0.40, month="2026-02")
    con.close()
    p = card_for(path, owner).process
    assert p.debates == {
        "approved": 1, "resized": 1, "rejected": 1, "blocked": 1, "withheld": 1,
        "awaiting_decision": 0, "running": 0,
    }  # fmt: skip
    assert p.decisions == 3  # a block by the limit checker is not a decision
    assert p.orders_cut.value == 1  # cut, not blocked
    assert p.withheld_turn_rate.value == pytest.approx(1 / 6)  # 5 analyst turns + 1 withheld
    assert p.cost_total.value == pytest.approx(1.0)
    assert p.cost_per_decision.value == pytest.approx(1.0 / 3)
    assert [(m.month, m.calls) for m in p.cost_by_month] == [("2026-01", 3), ("2026-02", 3)]
    assert [m.cost_usd for m in p.cost_by_month] == pytest.approx([0.30, 0.70])
    # AAA held D[1]..D[4] (3 sessions); CCC from D[6] to the latest, D[9] (3 sessions)
    assert p.average_holding_sessions.value == pytest.approx(3.0)


# --- calibration ---------------------------------------------------------------------------------


def debate(decision_id: str, conviction: float | None, p_thesis: float | None = None) -> DebateRow:
    return DebateRow(f"p-{decision_id}", "approved", True, False, 1, 0, 0.0, conviction, p_thesis,
                     decision_id)  # fmt: skip


def matured(decision_id: str, name: float, spy: float, side: OrderSide = OrderSide.BUY) -> Matured:
    return Matured(decision_id, side, name, spy)


def test_conviction_buckets_until_p_thesis_exists() -> None:
    debates = [
        debate("a", 0.9),
        debate("b", 0.8),
        debate("c", 0.3),
        debate("d", 0.6),
        debate("e", None),
    ]
    outcomes = [
        matured("a", 0.10, 0.02),  # beat SPY
        matured("b", -0.05, 0.02),  # lagged
        matured("c", 0.01, 0.03),  # lagged
        matured("d", 0.04, 0.01, OrderSide.SELL),  # a sale the name then beat SPY after: wrong
        matured("e", 0.5, 0.0),  # no conviction on record: not bucketed
    ]
    cal = calibration(debates, outcomes, CFG)
    assert cal.method == "conviction_buckets" and cal.label == CONVICTION_LABEL
    assert cal.label == "Conviction is not a probability" and cal.brier is None
    assert cal.horizon_days == 30 and cal.matured == 4
    assert [(b.low, b.high, b.matured, b.beat_spy) for b in cal.buckets] == [
        (0, 0.25, 0, 0), (0.25, 0.5, 1, 0), (0.5, 0.75, 1, 0), (0.75, 1, 2, 1),
    ]  # fmt: skip
    assert cal.buckets[3].share_beat_spy.value == 0.5
    empty = cal.buckets[0].share_beat_spy
    assert empty.value is None and empty.note is not None


def test_brier_score_once_decisions_carry_p_thesis() -> None:
    debates = [debate("a", 0.9, 0.9), debate("b", 0.8, 0.8), debate("c", 0.3, 0.3),
               debate("d", 0.6, 0.6), debate("old", 0.7)]  # fmt: skip
    outcomes = [matured("a", 0.1, 0.0), matured("b", 0.1, 0.0), matured("c", -0.1, 0.0),
                matured("d", -0.1, 0.0), matured("old", 0.1, 0.0)]  # fmt: skip
    cal = calibration(debates, outcomes, CFG)
    assert cal.method == "brier" and cal.matured == 4  # the one without p_thesis is left out
    assert cal.brier is not None and cal.brier.value == pytest.approx(0.125)
    assert cal.brier_always_half is not None and cal.brier_always_half.value == pytest.approx(0.25)


def test_calibration_reads_stored_debates_and_reviews(tmp_path: Path) -> None:
    con, owner, path = fund(tmp_path, prices())
    f = store.current(con, owner)
    assert f is not None
    plant_debate(con, owner, f.id, "a", conviction=0.8, review=(0.10, 0.02))
    plant_debate(con, owner, f.id, "b", conviction=0.9, review=(-0.10, 0.02))
    plant_debate(con, owner, f.id, "c", conviction=0.4)  # decided, not matured
    con.close()
    card = card_for(path, owner)
    assert card.matured_decisions == 2 and card.calibration.matured == 2
    top = card.calibration.buckets[-1]
    assert (top.matured, top.beat_spy, top.share_beat_spy.value) == (2, 1, 0.5)
    assert (ScorecardNoticeCode.CONVICTION_NOT_PROBABILITY, None) in codes(card)


# --- nothing writes; owners don't mix ------------------------------------------------------------


def test_the_scorecard_runs_on_a_read_only_connection(replayed: tuple[Path, str]) -> None:
    path, owner = replayed
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    con = read.read_only(path)
    f = store.current(con, owner)
    assert f is not None
    card = scorecard(con, owner, f, prices())
    assert card.sessions == 10 and con.total_changes == 0
    with pytest.raises(sqlite3.OperationalError, match=r"readonly|read-only"):
        con.execute("INSERT INTO owners (id, name, is_local, created_at) VALUES ('x', 'x', 0, 'x')")
    con.close()
    assert hashlib.sha256(path.read_bytes()).hexdigest() == digest


def test_another_owners_screens_and_debates_never_show(tmp_path: Path) -> None:
    con, owner, path = fund(tmp_path, prices())
    store_runs(con, owner, RUNS)
    f = store.current(con, owner)
    assert f is not None
    plant_debate(con, owner, f.id, "mine", cost=0.10)
    con.commit()
    mine = card_for(path, owner)

    con.execute(
        "INSERT INTO owners (id, name, is_local, created_at) VALUES ('o2', 'Other', 0, 'x')"
    )
    store_runs(con, "o2", [run("Theirs", D[0], ["DDD"])])
    con.execute(
        "INSERT INTO funds (id, owner_id, name, inception, starting_capital, created_at)"
        " VALUES ('f2', 'o2', 'Other fund', ?, 5, '2099-01-01')",
        (D[0].isoformat(),),
    )
    plant_debate(con, "o2", "f2", "theirs", cost=9.0, review=(0.5, 0.0))
    con.close()
    again = card_for(path, owner)
    assert again == mine
    assert all(u.screen_name != "Theirs" for b in again.books for u in b.runs)
    assert again.process.cost_total.value == pytest.approx(0.10) and again.matured_decisions == 0
    # and through the other owner's eyes there is no fund of ours to read
    con = read.read_only(path)
    other = store.current(con, "o2")
    assert other is not None and other.id == "f2"
    assert read.screen_runs(con, "o2")[0].screen_name == "Theirs"
    assert [d.cost_usd for d in read.debates(con, "o2", "f2")] == [9.0]
    assert read.debates(con, "o2", f.id) == [] and read.cost_by_month(con, "o2", f.id) == []
    con.close()


# --- review fixes --------------------------------------------------------------------------------


def test_a_rejected_debate_with_a_failed_check_is_not_an_order_cut(tmp_path: Path) -> None:
    """ "Orders the checker cut" counts debates that still traded, smaller: a failed check on a
    debate that was then rejected, or never decided, left no order to cut."""
    con, owner, path = fund(tmp_path, prices())
    f = store.current(con, owner)
    assert f is not None
    plant_debate(con, owner, f.id, "cut", outcome="resize", failed_checks=1)
    plant_debate(con, owner, f.id, "cut2", outcome="approve", failed_checks=2)
    plant_debate(con, owner, f.id, "rejected", outcome="reject", failed_checks=1)
    plant_debate(con, owner, f.id, "open", outcome=None, failed_checks=1)
    plant_debate(
        con, owner, f.id, "blocked", outcome="reject", actor="limit_checker", failed_checks=1
    )
    con.close()
    assert card_for(path, owner).process.orders_cut.value == 2


def test_a_holding_shows_the_rank_it_entered_on(tmp_path: Path) -> None:
    """AAA enters ranked 1; a later run ranks it 2. The contract's `rank` is the entry rank."""
    con, owner, path = fund(tmp_path, prices())
    store_runs(con, owner, [run("Alpha", D[0], ["AAA", "BBB"]), run("Alpha", D[4], ["BBB", "AAA"])])
    con.close()
    rules = by_id(card_for(path, owner))[ScorecardBookId.SCREEN_RULES]
    assert {h.ticker: h.rank for h in rules.holdings} == {"AAA": 1, "BBB": 2}
    ew = by_id(card_for(path, owner))[ScorecardBookId.EQUAL_WEIGHT_SCREEN]
    assert all(h.rank is None for h in ew.holdings)  # the equal-weight book has no entry rank


def test_a_score_outside_zero_to_one_is_left_out_not_clipped(tmp_path: Path) -> None:
    """A damaged conviction (1.7) must not take the scorecard down or land in the top bucket."""
    con, owner, path = fund(tmp_path, prices())
    f = store.current(con, owner)
    assert f is not None
    plant_debate(con, owner, f.id, "ok", conviction=0.8, review=(0.10, 0.02))
    plant_debate(con, owner, f.id, "bad", conviction=1.7, review=(0.10, 0.02))
    plant_debate(con, owner, f.id, "badp", conviction=0.6, p_thesis=-0.2, review=(0.10, 0.02))
    con.close()
    card = card_for(path, owner)
    assert card.matured_decisions == 3
    cal = card.calibration
    assert cal.method == "conviction_buckets" and cal.matured == 2  # the 1.7 is not bucketed
    assert [b.matured for b in cal.buckets] == [0, 0, 1, 1]


def test_a_build_that_ends_before_the_funds_latest_session_runs_no_shadow_book(
    tmp_path: Path,
) -> None:
    """Read on a build whose prices stop at D[6], a fund processed to D[9] gets no shadow book
    at all: marking three sessions at carried-forward closes would read as a flat result."""
    con, owner, path = fund(tmp_path, prices())
    store_runs(con, owner, RUNS)
    con.close()
    ro = read.read_only(path)
    f = store.current(ro, owner)
    assert f is not None
    card = scorecard(ro, owner, f, prices(end=6))
    ro.close()
    for book_id in (ScorecardBookId.EQUAL_WEIGHT_SCREEN, ScorecardBookId.SCREEN_RULES):
        b = by_id(card)[book_id]
        note = b.total_return.note
        assert b.total_return.value is None and note is not None and b.points == []
        assert f"prices end at {D[6]}" in note.message and str(D[9]) in note.message
    assert by_id(card)[ScorecardBookId.FUND].total_return.value is not None  # its own NAV rows


def test_a_holding_valued_at_a_stale_close_says_so(tmp_path: Path) -> None:
    """EEE trades through D[6] and then stops. The equal-weight book still holds it at D[9],
    valued at its D[6] close, and the holding carries that as a note."""
    book = prices({"EEE": [10, 10, 10, 10, 10, 10, 12]})
    con, owner, path = fund(tmp_path, book)
    store_runs(con, owner, [run("Alpha", D[0], ["AAA", "EEE"])])
    con.close()
    ro = read.read_only(path)
    f = store.current(ro, owner)
    assert f is not None
    card = scorecard(ro, owner, f, book)
    ro.close()
    held = {h.ticker: h for h in by_id(card)[ScorecardBookId.EQUAL_WEIGHT_SCREEN].holdings}
    note = held["EEE"].notes["weight"]
    assert note.code.value == "STALE_DATA" and str(D[6]) in note.message
    assert held["EEE"].weight is not None and held["AAA"].notes == {}
