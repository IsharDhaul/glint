"""One test per limit, with the sentence the UI shows (WT-22 steps 2–3)."""

from datetime import UTC, date, datetime, timedelta

import orjson
import pytest

from glint.contracts.enums import Direction, LimitId, LimitStage, NoteCode, Sector
from glint.contracts.fund import LimitResult, Mandate
from glint.contracts.room import LimitCheck
from glint.fund import limits as lc
from glint.fund.mandate import default_limits

TECH, ENERGY = Sector.TECHNOLOGY, Sector.ENERGY
CAL = tuple(date(2026, 11, 23) + timedelta(days=i) for i in range(10))
SESSION = CAL[-1]


def mandate(**change: object) -> Mandate:
    limits = default_limits().model_copy(update={"slippage_bps": 0, **change})
    return Mandate(
        fund_id="f1", version=3, limits=limits, created_at=datetime(2026, 12, 1, tzinfo=UTC)
    )


def book(cash: float = 600_000, peak: float = 1_000_000, traded: float = 0.0) -> lc.Book:
    """NAV 1,000,000: Technology 30% (AAA 15%, BBB 15%), Energy 10% (EEE), cash 60%."""
    return lc.Book(
        cash=cash,
        holdings=(
            lc.Holding("AAA", TECH, 1_500, 100.0),
            lc.Holding("BBB", TECH, 1_500, 100.0),
            lc.Holding("EEE", ENERGY, 1_000, 100.0),
        ),
        peak_nav=peak,
        traded_today=traded,
    )


def prices(ticker: str = "CCC", *, close: float | None = 100.0, age: int = 0,
           adv: float | None = 100_000_000) -> lc.Prices:  # fmt: skip
    quote = lc.Quote(close=close, close_date=CAL[-1 - age], adv=adv)
    others = {t: lc.Quote(100.0, SESSION, 100_000_000) for t in ("AAA", "BBB", "EEE")}
    return lc.Prices(session=SESSION, calendar=CAL, quotes={**others, ticker: quote})


def run(size: float, ticker: str = "CCC", *, sector: Sector | None = TECH,
        direction: Direction = Direction.LONG, b: lc.Book | None = None,
        p: lc.Prices | None = None, m: Mandate | None = None) -> LimitCheck:  # fmt: skip
    trade = lc.ProposedTrade(ticker, sector, direction, size)
    return lc.check(b or book(), trade, p or prices(ticker), m or mandate(), LimitStage.PROPOSAL)


def result(c: LimitCheck, limit: LimitId) -> LimitResult:
    (found,) = [r for r in c.results if r.limit is limit]
    return found


def test_one_result_per_limit_in_a_fixed_order() -> None:
    c = run(0.05)
    assert [r.limit for r in c.results] == list(LimitId)
    assert (c.stage, c.mandate_version) == (LimitStage.PROPOSAL, 3)


def test_sector_reads_as_the_plan_sentence() -> None:
    r = result(run(0.077), LimitId.SECTOR)
    assert r.sentence == "Technology would be 37.7% against a 35% limit."
    assert (r.passed, r.threshold) == (False, 0.35)
    assert r.value == pytest.approx(0.377)


def test_sector_passes_inside_and_the_max_stops_at_the_limit() -> None:
    c = run(0.04)
    r = result(c, LimitId.SECTOR)
    assert r.passed and r.sentence == "Technology would be 34.0% against a 35% limit."
    assert c.passed
    assert c.max_size == pytest.approx(0.05, abs=1e-6)  # 30% + 5% = the 35% limit
    assert c.max_size <= 0.05


def test_single_name() -> None:
    c = run(0.16, sector=ENERGY)
    r = result(c, LimitId.SINGLE_NAME)
    assert r.sentence == "CCC would be 16.0% against a 15% limit."
    assert not r.passed and not c.passed
    assert c.max_size == pytest.approx(0.15, abs=1e-6)


def test_a_breach_never_reads_as_equal_to_the_limit() -> None:
    r = result(run(0.150004, sector=ENERGY), LimitId.SINGLE_NAME)
    assert not r.passed
    assert r.sentence == "CCC would be 15.0004% against a 15% limit."


def test_trimming_a_name_above_its_limit_is_allowed() -> None:
    b = lc.Book(cash=100_000, holdings=(lc.Holding("AAA", TECH, 2_000, 100.0),
               lc.Holding("EEE", ENERGY, 7_000, 100.0)), peak_nav=1_000_000)  # fmt: skip
    r = result(run(0.18, "AAA", b=b, p=prices("AAA")), LimitId.SINGLE_NAME)
    assert r.passed
    assert r.sentence == (
        "AAA would be 18.0% against a 15% limit: allowed, because the trade brings it down "
        "from 20.0%."
    )


def test_cash_floor() -> None:
    b = book(cash=50_000)  # NAV 450,000
    c = run(0.10, sector=ENERGY, b=b)
    r = result(c, LimitId.CASH_FLOOR)
    assert not r.passed
    assert r.sentence == "Cash would be 1.1% against a 5% floor."
    assert r.value == pytest.approx((50_000 - 45_000) / 450_000)


def test_cash_floor_counts_slippage_and_commission() -> None:
    m = mandate(slippage_bps=10, commission_per_order=50)
    c = run(0.10, sector=ENERGY, m=m)
    cost = 100_000 * 1.001 + 50
    nav_after = 1_000_000 - 100_000 * 0.001 - 50
    assert result(c, LimitId.CASH_FLOOR).value == pytest.approx((600_000 - cost) / nav_after)


def test_order_vs_adv() -> None:
    r = result(run(0.02, sector=ENERGY, p=prices(adv=1_000_000)), LimitId.ORDER_VS_ADV)
    assert not r.passed
    assert r.value == pytest.approx(0.02 * 1_000_000 / 1_000_000)
    assert r.sentence == (
        "The order would be 2.0% of CCC's 3-month average daily dollar volume against a 1% limit."
    )
    c = run(0.10, sector=ENERGY, p=prices(adv=1_000_000))
    assert c.max_size == pytest.approx(0.01, abs=1e-6)  # 1% of ADV is $10,000 = 1% of NAV


def test_order_vs_adv_fails_closed_without_volume_history() -> None:
    r = result(run(0.01, sector=ENERGY, p=prices(adv=None)), LimitId.ORDER_VS_ADV)
    assert not r.passed and r.value is None
    assert r.note is not None and r.note.code is NoteCode.INSUFFICIENT_HISTORY


def test_daily_turnover() -> None:
    c = run(0.08, sector=ENERGY, b=book(traded=150_000))
    r = result(c, LimitId.DAILY_TURNOVER)
    assert not r.passed
    assert r.sentence == "Trading this session would be 23.0% of NAV against a 20% limit."
    assert c.max_size == pytest.approx(0.05, abs=1e-6)


def test_no_shorts() -> None:
    c = run(0.05, direction=Direction.SHORT)
    r = result(c, LimitId.NO_SHORTS)
    assert not r.passed and not c.passed
    assert r.sentence == "Fund v1 holds longs and cash only: this would open a short in CCC."
    assert c.max_size == 0.0  # nothing in a short passes: no trade
    assert result(run(0.05), LimitId.NO_SHORTS).sentence == "The trade opens no short position."


def test_no_shorts_holds_even_if_a_mandate_allows_them() -> None:
    # The mandate's validation refuses allow_shorts, and the checker doesn't read it either.
    c = run(0.05, direction=Direction.SHORT, m=mandate(allow_shorts=True))
    assert not result(c, LimitId.NO_SHORTS).passed


def test_selling_more_than_is_held_is_a_short() -> None:
    assert not result(run(-0.01, "AAA", p=prices("AAA")), LimitId.NO_SHORTS).passed


def test_stale_price() -> None:
    fresh = result(run(0.01, sector=ENERGY), LimitId.STALE_PRICE)
    assert fresh.passed
    assert (
        fresh.sentence
        == "CCC's last close (2026-12-02) is 0 sessions old against a 1-session limit."
    )
    one = result(run(0.01, sector=ENERGY, p=prices(age=1)), LimitId.STALE_PRICE)
    assert one.passed and "is 1 session old" in one.sentence
    c = run(0.01, sector=ENERGY, p=prices(age=2))
    r = result(c, LimitId.STALE_PRICE)
    assert not r.passed and r.value == 2.0 and r.threshold == 1.0
    assert c.max_size == 0.0  # no trading at all on a stale price


def test_stale_price_blocks_sells_too() -> None:
    c = run(0.05, "AAA", p=prices("AAA", age=3))
    assert not result(c, LimitId.STALE_PRICE).passed
    assert c.max_size == pytest.approx(0.15)  # the current weight: no trade


def test_stale_price_fails_closed() -> None:
    no_close = run(0.01, sector=ENERGY, p=prices(close=None))
    assert not no_close.passed and no_close.max_size == 0.0
    assert all(r.value is None for r in no_close.results if r.limit is LimitId.SINGLE_NAME)
    unset = run(0.01, sector=ENERGY, m=mandate(stale_price_max_sessions=None))
    assert not result(unset, LimitId.STALE_PRICE).passed
    off_calendar = lc.Prices(session=date(2026, 12, 25), calendar=CAL, quotes=prices().quotes)
    r = result(run(0.01, sector=ENERGY, p=off_calendar), LimitId.STALE_PRICE)
    assert not r.passed and r.note is not None and r.note.code is NoteCode.STALE_DATA


def test_drawdown_brake_stops_buying_but_not_selling() -> None:
    b = book(peak=1_200_000)  # NAV 1,000,000: 16.7% below the peak
    buy = run(0.01, sector=ENERGY, b=b)
    r = result(buy, LimitId.DRAWDOWN_BRAKE)
    assert not r.passed and buy.max_size == 0.0
    assert (
        r.sentence
        == "The fund is 16.7% below its peak, past the 15% drawdown brake: no new buying."
    )
    add = run(0.16, "AAA", b=b, p=prices("AAA"))
    assert not result(add, LimitId.DRAWDOWN_BRAKE).passed
    sell = run(0.10, "AAA", b=b, p=prices("AAA"))
    assert result(sell, LimitId.DRAWDOWN_BRAKE).passed and sell.passed
    calm = result(run(0.01, sector=ENERGY), LimitId.DRAWDOWN_BRAKE)
    assert calm.sentence == "The fund is at its peak; the drawdown brake is at 15%."


def test_unknown_sector_fails_a_buy_but_not_a_sell() -> None:
    r = result(run(0.01, sector=None), LimitId.SECTOR)
    assert not r.passed and r.value is None and r.note is not None
    assert "no Glint sector for CCC" in r.sentence
    b = lc.Book(cash=400_000, holdings=(lc.Holding("AAA", None, 1_500, 100.0),), peak_nav=550_000)
    assert result(run(0.10, "AAA", sector=None, b=b, p=prices("AAA")), LimitId.SECTOR).passed


def test_selling_is_sized_by_liquidity() -> None:
    c = run(0.0, "AAA", p=prices("AAA", adv=5_000_000))  # 1% of ADV = $50,000 = 5% of NAV
    assert not c.passed
    assert c.max_size == pytest.approx(0.10, abs=1e-6)  # from 15% down to 10%
    assert c.max_size >= 0.10


def test_same_inputs_same_answer_at_every_stage() -> None:
    trade = lc.ProposedTrade("CCC", TECH, Direction.LONG, 0.077)
    a = lc.check(book(), trade, prices(), mandate(), LimitStage.PROPOSAL)
    b = lc.check(book(), trade, prices(), mandate(), LimitStage.DECISION)
    assert a.results == b.results and a.max_size == b.max_size
    assert b.stage is LimitStage.DECISION


def test_order_quantity_is_the_checked_order() -> None:
    assert lc.order_quantity(book(), "CCC", 100.0, 0.05) == pytest.approx(500)
    assert lc.order_quantity(book(), "AAA", 100.0, 0.10) == pytest.approx(-500)


@pytest.mark.parametrize(
    "bad",
    [
        lc.Book(cash=-1, holdings=(), peak_nav=0),
        lc.Book(cash=0, holdings=(), peak_nav=0),
        lc.Book(
            cash=1, holdings=(lc.Holding("A", TECH, 1, 1), lc.Holding("A", TECH, 1, 1)), peak_nav=1
        ),
        lc.Book(cash=1, holdings=(lc.Holding("A", TECH, -1, 1),), peak_nav=1),
    ],
)
def test_inputs_it_cannot_reason_about_are_refused(bad: lc.Book) -> None:
    with pytest.raises(lc.LimitInputError):
        run(0.01, b=bad)


def test_average_daily_dollar_volume() -> None:
    bars = [(10.0, 100.0)] * 62
    assert lc.average_daily_dollar_volume(bars) is None
    assert lc.average_daily_dollar_volume([(1.0, 1.0), *bars, (20.0, 100.0)]) == pytest.approx(
        (62 * 1000 + 2000) / 63
    )


def test_inputs_record_is_json_ready() -> None:
    data = lc.inputs_record(book(), lc.ProposedTrade("CCC", TECH, Direction.LONG, 0.05), prices())
    assert orjson.loads(orjson.dumps(data))["proposal"] == {
        "ticker": "CCC", "sector": "Technology", "direction": "long", "size": 0.05,
    }  # fmt: skip


# --- Review fixes: ways around the limits that must stay closed -----------------------------


def test_a_proposal_whose_sector_disagrees_with_the_book_is_refused() -> None:
    # AAA is Technology in the book; calling it Energy would dodge the 35% sector limit.
    with pytest.raises(lc.LimitInputError, match="the book says"):
        run(0.14, "AAA", sector=ENERGY, p=prices("AAA"))


def test_a_calendar_that_does_not_reach_the_close_fails_closed() -> None:
    old = lc.Quote(close=100.0, close_date=date(2026, 9, 1), adv=100_000_000)
    short_cal = lc.Prices(session=SESSION, calendar=(SESSION,), quotes={"CCC": old})
    r = result(run(0.01, sector=ENERGY, p=short_cal), LimitId.STALE_PRICE)
    assert not r.passed and r.note is not None and r.note.code is NoteCode.STALE_DATA
    weekend = lc.Quote(close=100.0, close_date=date(2026, 12, 6), adv=1e8)
    cal = (*CAL, date(2026, 12, 7))
    off = lc.Prices(session=cal[-1], calendar=cal, quotes={"CCC": weekend})
    assert not result(run(0.01, sector=ENERGY, p=off), LimitId.STALE_PRICE).passed


def test_a_cost_the_fund_cannot_pay_fails_instead_of_flipping_signs() -> None:
    b = lc.Book(cash=1_000, holdings=(lc.Holding("EEE", ENERGY, 90, 100.0),), peak_nav=10_000)
    c = run(0.10, sector=ENERGY, b=b, m=mandate(commission_per_order=5_000))
    cash = result(c, LimitId.CASH_FLOOR)
    assert not cash.passed and cash.value is None
    assert cash.sentence.startswith("Cash would be negative")
    assert not c.passed and c.max_size == 0.0


def test_a_drawdown_breach_never_reads_like_a_pass() -> None:
    near = result(
        run(0.01, sector=ENERGY, b=book(peak=1_000_000 / (1 - 0.14996))), LimitId.DRAWDOWN_BRAKE
    )
    assert near.passed
    assert near.sentence == "The fund is 14.996% below its peak; the drawdown brake is at 15%."
    past = result(
        run(0.01, sector=ENERGY, b=book(peak=1_000_000 / (1 - 0.15004))), LimitId.DRAWDOWN_BRAKE
    )
    assert not past.passed and "past the 15% drawdown brake" in past.sentence


def test_a_zero_short_has_no_negative_zero() -> None:
    r = result(run(0.0, direction=Direction.SHORT), LimitId.NO_SHORTS)
    assert not r.passed and str(r.value) == "0.0"


def test_selling_everything_sells_exactly_what_is_held() -> None:
    held = 14566.55491513544
    b = lc.Book(cash=4.0, holdings=(lc.Holding("EEE", ENERGY, held, 1.0),), peak_nav=20_000)
    assert lc.order_quantity(b, "EEE", 1.125, 0.0) == -held
