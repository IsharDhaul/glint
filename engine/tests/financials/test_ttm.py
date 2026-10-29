"""TTM: 4 contiguous quarters, FY at a fiscal year end, never across a fiscal-year change."""

from datetime import date

import pytest

from glint.contracts.enums import LineItem, Taxonomy
from glint.financials.periods import Period
from glint.financials.quarters import discrete_quarters, fiscal_years
from glint.financials.select import Rejections, Value, select_item, usable_facts
from glint.financials.ttm import four_quarters, ttm_series
from tests.financials.conftest import concepts, fixture_facts

D = date.fromisoformat


def _v(start: str, end: str, value: float, *, derived: bool = False) -> Value:
    return Value(
        item=LineItem.REVENUE,
        period=Period(end=D(end), start=D(start)),
        value=value,
        unit="USD",
        source_tag="Revenues",
        source_accn=f"a-{end}",
        filed=D(end),
        first_filed_value=value,
        first_filed_date=D(end),
        derived=derived,
    )


QUARTERS = [
    _v("2024-10-01", "2024-12-31", 9),
    _v("2025-01-01", "2025-03-31", 10),
    _v("2025-04-01", "2025-06-30", 11),
    _v("2025-07-01", "2025-09-30", 12),
    _v("2025-10-01", "2025-12-31", 13, derived=True),
]


def _q(*vs: Value) -> dict[date, Value]:
    return {v.period.end: v for v in vs}


def test_sum_of_four_contiguous_quarters() -> None:
    res = ttm_series({}, _q(*QUARTERS), concepts().durations)
    assert list(res.values) == [D("2025-09-30"), D("2025-12-31")]
    t = res.values[D("2025-12-31")]
    assert t.value == 10 + 11 + 12 + 13
    assert t.period == Period(end=D("2025-12-31"), start=D("2025-01-01"))
    assert t.derived and t.source_tag is None and t.source_accn == "a-2025-12-31"
    assert len(t.inputs) == 4
    assert not res.values[D("2025-09-30")].derived


def test_missing_quarter_means_no_ttm() -> None:
    qs = _q(*(q for q in QUARTERS if q.period.end != D("2025-06-30")))
    assert ttm_series({}, qs, concepts().durations).values == {}
    assert four_quarters(D("2026-03-31"), qs) is None


def test_fy_end_uses_fy_and_checks_quarters() -> None:
    fy = _v("2025-01-01", "2025-12-31", 46)
    res = ttm_series({fy.period.end: fy}, _q(*QUARTERS), concepts().durations)
    assert res.values[D("2025-12-31")] == fy
    assert res.warnings == []
    off = _v("2025-01-01", "2025-12-31", 50)
    res = ttm_series({off.period.end: off}, _q(*QUARTERS), concepts().durations)
    assert res.values[D("2025-12-31")].value == 50
    assert len(res.warnings) == 1 and "2025-12-31" in res.warnings[0]


def test_fy_alone_still_gives_ttm() -> None:
    """A semiannual or annual-only filer: TTM exists at fiscal year ends only."""
    fy = _v("2025-01-01", "2025-12-31", 46)
    assert ttm_series({fy.period.end: fy}, {}, concepts().durations).values == {fy.period.end: fy}


def test_non_additive_has_ttm_only_at_fy() -> None:
    fy = _v("2025-01-01", "2025-12-31", 46)
    res = ttm_series({fy.period.end: fy}, _q(*QUARTERS), concepts().durations, additive=False)
    assert list(res.values) == [D("2025-12-31")]


def test_no_ttm_across_a_fiscal_year_change() -> None:
    res = ttm_series({}, _q(*QUARTERS), concepts().durations, breaks=[D("2025-06-30")])
    assert res.values == {}
    res = ttm_series({}, _q(*QUARTERS), concepts().durations, breaks=[D("2025-09-30")])
    assert list(res.values) == [D("2025-09-30")]


def test_four_quarters_that_do_not_span_a_year_are_rejected() -> None:
    """Contiguous but short (e.g. a 2-month stub): no TTM."""
    qs = [
        _v("2025-01-01", "2025-03-31", 1),
        _v("2025-04-01", "2025-06-30", 1),
        _v("2025-07-01", "2025-09-30", 1),
        _v("2025-10-01", "2025-11-20", 1),
    ]
    assert ttm_series({}, _q(*qs), concepts().durations).values == {}


@pytest.mark.parametrize(
    ("ticker", "fy_end"),
    [("AAPL", "2025-09-27"), ("MSFT", "2026-06-30"), ("KO", "2025-12-31"), ("NVDA", "2026-01-25")],
)
@pytest.mark.parametrize("item", [LineItem.REVENUE, LineItem.NET_INCOME, LineItem.CFO])
def test_ttm_at_fy_end_matches_fy_and_quarters(ticker: str, fy_end: str, item: LineItem) -> None:
    """Acceptance: TTM at the last FY end = FY (within 0.5%), and Σ4 discrete quarters = TTM."""
    cm = concepts()
    usable = usable_facts(fixture_facts(ticker), cm, Taxonomy.US_GAAP, "USD", Rejections())
    vals = select_item(cm[item], Taxonomy.US_GAAP, usable[item])
    fys = fiscal_years(vals, cm.durations)
    qs = discrete_quarters(vals, cm.durations)
    res = ttm_series(fys, qs, cm.durations)
    end = D(fy_end)
    assert res.values[end].value == pytest.approx(fys[end].value, rel=0.005)
    four = four_quarters(end, qs)
    assert four is not None
    assert sum(q.value for q in four) == res.values[end].value
    # Older years may warn (e.g. MSFT FY2016 was restated for ASC 606; its old 10-Qs weren't).
    assert not [w for w in res.warnings if fy_end in w]
