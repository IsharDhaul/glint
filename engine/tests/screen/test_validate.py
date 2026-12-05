from typing import Any

import pytest
from pydantic import ValidationError

from glint.contracts.metrics import MetricRegistry
from glint.contracts.screen import Screen
from glint.screen.validate import InvalidScreenError, check_screen, describe


def _screen(**overrides: Any) -> Screen:
    return Screen.model_validate(overrides)


def _cond(metric: str, cmp: str, value: Any = None, **kw: Any) -> dict[str, Any]:
    return {"metric": metric, "cmp": cmp, "value": value, **kw}


def test_valid_screen_has_no_warnings(live_registry: MetricRegistry) -> None:
    s = _screen(filters={"op": "and", "children": [_cond("roic", "gte", 0.15)]})
    assert check_screen(s, live_registry) == []


def test_unknown_metric_is_rejected(live_registry: MetricRegistry) -> None:
    s = _screen(filters={"op": "and", "children": [_cond("roic; DROP TABLE", "gte", 0.15)]})
    with pytest.raises(InvalidScreenError) as exc:
        check_screen(s, live_registry)
    assert exc.value.issues[0].path == ["filters", "children", 0, "metric"]
    assert "unknown metric" in exc.value.message


def test_planned_metric_is_rejected_unless_synthetic(
    live_registry: MetricRegistry, strict_registry: MetricRegistry
) -> None:
    s = _screen(filters={"op": "and", "children": [_cond("roic", "gte", 0.15)]})
    with pytest.raises(InvalidScreenError, match="not live"):
        check_screen(s, strict_registry)
    assert check_screen(s, live_registry) == []


def test_comparator_must_suit_unit(live_registry: MetricRegistry) -> None:
    s = _screen(filters={"op": "and", "children": [_cond("dps_no_cut_5y", "pct_rank_gte", 0.5)]})
    with pytest.raises(InvalidScreenError, match="not allowed"):
        check_screen(s, live_registry)


def test_between_order_weights_and_depth_are_shape_errors() -> None:
    with pytest.raises(ValidationError, match="lo ≤ hi"):
        _screen(filters={"op": "and", "children": [_cond("pe_ttm", "between", [20, 8])]})
    with pytest.raises(ValidationError):
        _screen(rank={"factors": [{"metric": "roic", "weight": 0}]})
    leaf = _cond("roic", "gte", 0.1)
    deep = {"op": "and", "children": [{"op": "or", "children": [
        {"op": "and", "children": [{"op": "or", "children": [leaf]}]}]}]}  # fmt: skip
    with pytest.raises(ValidationError, match="3 deep"):
        _screen(filters=deep)


def test_neutral_and_duplicate_rank_factors_are_rejected(live_registry: MetricRegistry) -> None:
    s = _screen(rank={"factors": [{"metric": "market_cap", "weight": 1}]})
    with pytest.raises(InvalidScreenError, match="no better direction"):
        check_screen(s, live_registry)
    s = _screen(
        rank={"factors": [{"metric": "roic", "weight": 1}, {"metric": "roic", "weight": 2}]}
    )
    with pytest.raises(InvalidScreenError, match="already a rank factor"):
        check_screen(s, live_registry)


def test_whole_number_percent_warns(live_registry: MetricRegistry) -> None:
    s = _screen(
        filters={
            "op": "and",
            "children": [
                _cond("roic", "gte", 15),
                _cond("pe_ttm", "lte", 15),  # a multiple: fine
                _cond("gross_margin", "between", [0.2, 40]),
            ],
        }
    )
    warnings = check_screen(s, live_registry)
    assert warnings == [
        "ROIC filter: the threshold is 1500.0%, which is unusually large; did you mean 15.0%?",
        "Gross margin filter: the threshold is 20.0% to 4000.0%, which is unusually large; "
        "did you mean 20.0% to 40.0%?",
    ]


def test_pp_warning_uses_points(live_registry: MetricRegistry) -> None:
    s = _screen(filters={"op": "and", "children": [_cond("operating_margin_change_yoy", "gt", 5)]})
    assert check_screen(s, live_registry) == [
        "Operating margin change filter: the threshold is +500.0 pp, which is unusually large; "
        "did you mean +5.0 pp?"
    ]


def test_two_filters_on_one_metric_are_numbered(live_registry: MetricRegistry) -> None:
    s = _screen(
        filters={
            "op": "and",
            "children": [
                _cond("roic", "gte", 0.1),
                {"op": "or", "children": [_cond("roic", "lte", 90)]},
            ],
        }
    )
    assert check_screen(s, live_registry)[0].startswith("ROIC filter #2: ")


# Screens that fail or warn, one per kind of message (WT-19: no message names a path).
_BAD: list[dict[str, Any]] = [
    {"filters": {"op": "and", "children": [_cond("no_such_metric", "gte", 1)]}},
    {"filters": {"op": "and", "children": [{"op": "or", "children": [_cond("roic", "eq", "x")]}]}},
    {"filters": {"op": "and", "children": [_cond("sector", "eq", "Nope")]}},
    {"filters": {"op": "and", "children": [_cond("roic", "gte", 25)]}},
    {"columns": ["ticker", "rank_score"]},
    {"columns": ["ticker", "no_such_metric"]},
    {"rank": {"factors": [{"metric": "roic", "weight": 1}, {"metric": "roic", "weight": 1}]}},
    {"rank": {"factors": [{"metric": "market_cap", "weight": 1}]}},
    {"sort": {"by": "no_such_metric"}},
    {"universe": {"exchanges": []}},
]


@pytest.mark.parametrize("screen", _BAD)
def test_no_message_names_a_path(screen: dict[str, Any], live_registry: MetricRegistry) -> None:
    try:
        s = _screen(**screen)
    except ValidationError:
        pytest.skip("rejected by the model before validation")
    try:
        messages = check_screen(s, live_registry)
    except InvalidScreenError as exc:
        messages = [exc.message]
        assert exc.issues[0].path  # the machine path is still there, on the issue
    assert messages
    for m in messages:
        assert "filters." not in m and "children" not in m and ".metric" not in m, m


def test_error_names_the_filter(live_registry: MetricRegistry) -> None:
    s = _screen(filters={"op": "and", "children": [_cond("sector", "eq", "Nope")]})
    with pytest.raises(InvalidScreenError) as exc:
        check_screen(s, live_registry)
    assert exc.value.message.startswith("Sector filter: ")
    s = _screen(rank={"factors": [{"metric": "market_cap", "weight": 1}]})
    with pytest.raises(InvalidScreenError) as exc:
        check_screen(s, live_registry)
    assert exc.value.message.startswith("rank factor Market cap: ")


def test_rank_score_column_needs_a_rank(live_registry: MetricRegistry) -> None:
    with pytest.raises(InvalidScreenError, match="add a ranking to show this column") as exc:
        check_screen(_screen(columns=["ticker", "rank_score"]), live_registry)
    assert exc.value.issues[0].path == ["columns", 1]


def test_rank_sum_within_sector_is_rejected(live_registry: MetricRegistry) -> None:
    s = _screen(
        rank={
            "method": "rank_sum",
            "within": "sector",
            "factors": [{"metric": "roic", "weight": 1}, {"metric": "fcf_yield", "weight": 1}],
        }
    )
    with pytest.raises(InvalidScreenError, match="average percentile"):
        check_screen(s, live_registry)


def test_empty_exchanges_is_rejected(live_registry: MetricRegistry) -> None:
    with pytest.raises(InvalidScreenError, match="at least one exchange"):
        check_screen(_screen(universe={"exchanges": []}), live_registry)


def test_describe_odd_paths(live_registry: MetricRegistry) -> None:
    """Every path gets words, never a crash: groups, out-of-range indexes, other sections."""
    s = _screen(
        filters={"op": "and", "children": [{"op": "or", "children": [_cond("roic", "gte", 0.1)]}]},
        columns=["ticker", "roic"],
    )
    r = live_registry
    assert describe(["filters"], s, r) == "Filters"
    assert describe(["filters", "children", 0], s, r) == "a filter group"
    assert describe(["filters", "children", 0, "children", 0, "value"], s, r) == "ROIC filter"
    assert describe(["filters", "children", 9, "metric"], s, r) == "a filter group"
    assert describe(["rank", "factors", 0, "metric"], s, r) == "Ranking"  # no rank block
    assert describe(["columns", 1], s, r) == "column ROIC"
    assert describe(["columns", 7], s, r) == "Columns"
    assert describe(["sort", "then", 0, "by"], s, r) == "Sort order"
    assert describe(["universe", "exchanges"], s, r) == "Exchanges"
    assert describe(["limit"], s, r) == "Limit"
    assert describe([], s, r) == "Screen"
