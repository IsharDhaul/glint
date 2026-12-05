"""EXTREME_VALUE (WT-19): every value outside its plausibility bounds carries it; no value changes."""

from pathlib import Path

import duckdb
import polars as pl
import pytest

from glint.contracts.enums import NON_NULL_NOTE_CODES, NoteCode, Unit
from glint.contracts.metrics import load_registry
from glint.core.errors import ContractError
from glint.fixtures.synthetic import generate, write_build
from glint.metrics.io import read_sql
from glint.metrics.params import Bound, load_params, load_thresholds, parse_bounds
from glint.metrics.plausibility import (
    apply_plausibility,
    check_bounds,
    is_outside,
    message,
    range_text,
)
from glint.metrics.stage import MetricsOutput

EXTREME = NoteCode.EXTREME_VALUE.value
BOUNDS = load_params().plausibility


def _outside_expr(b: Bound) -> pl.Expr:
    v = pl.col("value")
    lo = v < b.low if b.low is not None else pl.lit(False)
    hi = v > b.high if b.high is not None else pl.lit(False)
    return v.is_not_null() & (lo | hi)


# --- config ---------------------------------------------------------------------------------------


def test_every_bound_names_a_numeric_live_metric() -> None:
    reg = load_registry()
    check_bounds(BOUNDS, reg)
    live = {m.id for m in reg.live()}
    assert [b.metric_id for b in BOUNDS if b.metric_id not in live] == []
    assert len({b.metric_id for b in BOUNDS}) == len(BOUNDS)


def test_roic_bound_is_the_briefs_example() -> None:
    """PLAN.md §5.2 WT-19: 'ROIC above 100% or below −100%'; EXPE's 154.8% is outside."""
    roic = next(b for b in BOUNDS if b.metric_id == "roic")
    assert (roic.low, roic.high) == (-1.0, 1.0)
    assert is_outside(roic, 1.548)


def test_sizes_prices_returns_and_scores_have_no_bounds() -> None:
    reg = load_registry()
    bounded = {b.metric_id for b in BOUNDS}
    for metric_id in ("market_cap", "price", "revenue_ttm", "return_12m", "piotroski_f"):
        assert metric_id in reg and metric_id not in bounded
    assert all(reg.get(b.metric_id).unit is not Unit.USD for b in BOUNDS)  # type: ignore[union-attr]


@pytest.mark.parametrize(
    ("doc", "error"),
    [
        ({"roic": [None, None]}, "both sides are null"),
        ({"roic": [1.0, -1.0]}, "not below"),
        ({"roic": [1.0, 1.0]}, "not below"),
        ({"roic": [1.0]}, "expected \\[low, high\\]"),
        ({"roic": 1.0}, "expected \\[low, high\\]"),
        ({"roic": [float("nan"), 1.0]}, "not a finite number"),
        ({"roic": [-1.0, float("inf")]}, "not a finite number"),
        ({"roic": ["x", 1.0]}, "not a finite number"),
        ({"roic": [True, 2.0]}, "not a finite number"),
    ],
)
def test_parse_bounds_rejects_bad_entries(doc: dict[str, object], error: str) -> None:
    with pytest.raises(ContractError, match=error):
        parse_bounds(doc)  # type: ignore[arg-type]


def test_check_bounds_rejects_unknown_and_bool_metrics() -> None:
    reg = load_registry()
    with pytest.raises(ContractError, match="not a metric"):
        check_bounds([Bound("roicc", -1.0, 1.0)], reg)
    with pytest.raises(ContractError, match="yes/no"):
        check_bounds([Bound("dps_no_cut_5y", 0.0, 1.0)], reg)


def test_parse_bounds_reads_the_config_section() -> None:
    assert parse_bounds(load_thresholds()["plausibility"]) == BOUNDS
    assert parse_bounds(None) == ()


# --- the rule -------------------------------------------------------------------------------------


def test_range_text_uses_the_units_the_ui_shows() -> None:
    assert range_text(Bound("roic", -1.0, 1.0), Unit.FRAC) == "-100.0% to 100.0%"
    assert range_text(Bound("pe_ttm", None, 1000.0), Unit.X) == "at most 1,000.00x"
    assert range_text(Bound("dso", 0.0, 730.0), Unit.DAYS) == "0 days to 730 days"
    assert range_text(Bound("x", 0.0, None), Unit.FRAC) == "at least 0.0%"
    assert message(Bound("roic", -1.0, 1.0), Unit.FRAC) == (
        "outside the usual range (-100.0% to 100.0%): check the inputs"
    )


def _frame() -> pl.DataFrame:
    return pl.DataFrame(
        {
            "cik": ["1", "2", "3", "4", "5", "6"],
            "roic": [1.548, 1.0, -1.0, -1.2, None, 0.2],
            "roic__code": [None, None, None, "ASSUMED_TAX_RATE", "MISSING_INPUT", "DERIVED_INPUT"],
            "roic__msg": [
                None,
                None,
                None,
                "used the 21% rate",
                "no ebit",
                "uses derived input: x",
            ],
        }
    )


def test_outside_values_get_extreme_value_and_keep_their_value() -> None:
    reg = load_registry()
    before = _frame()
    after = apply_plausibility(before, reg, [Bound("roic", -1.0, 1.0)])
    assert after["roic"].to_list() == before["roic"].to_list()  # values never change
    assert after["roic__code"].to_list() == [
        EXTREME,  # 154.8% (EXPE on the 24 Nov build)
        None,  # exactly on a bound is inside
        None,
        EXTREME,  # displaces ASSUMED_TAX_RATE ...
        "MISSING_INPUT",  # a null keeps its null reason
        "DERIVED_INPUT",  # inside: its note stays
    ]
    msgs = after["roic__msg"].to_list()
    assert msgs[0] == "outside the usual range (-100.0% to 100.0%): check the inputs"
    assert msgs[3] == msgs[0] + "; also: used the 21% rate"  # ... and keeps it in the message
    assert msgs[4:] == ["no ebit", "uses derived input: x"]


def test_nan_and_infinity_are_treated_alike_in_both_forms() -> None:
    """NaN is never flagged (polars would sort it above every bound); infinity is outside."""
    b = Bound("roic", -1.0, 1.0)
    frame = pl.DataFrame(
        {"cik": ["1", "2", "3"], "roic": [float("nan"), float("inf"), float("-inf")],
         "roic__code": [None, None, None], "roic__msg": [None, None, None]},
        schema_overrides={"roic__code": pl.String, "roic__msg": pl.String},
    )  # fmt: skip
    codes = apply_plausibility(frame, load_registry(), [b])["roic__code"].to_list()
    assert codes == [None, EXTREME, EXTREME]
    assert [is_outside(b, x) for x in frame["roic"].to_list()] == [False, True, True]


def test_a_bound_for_a_metric_not_in_the_frame_is_skipped() -> None:
    frame = _frame()
    assert apply_plausibility(frame, load_registry(), [Bound("pe_ttm", None, 1000.0)]).equals(frame)


# --- whole snapshots ------------------------------------------------------------------------------


def _check_snapshot(snapshot: pl.DataFrame, notes: pl.DataFrame) -> int:
    """Every bounded value outside its range has an EXTREME_VALUE note, and every EXTREME_VALUE
    note is on such a value (both directions). Returns the number of extreme cells."""
    n = 0
    for b in BOUNDS:
        if b.metric_id not in snapshot.columns:
            continue
        cells = snapshot.select("cik", pl.col(b.metric_id).alias("value")).join(
            notes.filter(pl.col("metric_id") == b.metric_id).select("cik", "code"),
            on="cik",
            how="left",
        )
        out = cells.filter(_outside_expr(b))
        assert out.filter(pl.col("code") != EXTREME).height == 0, (b, out.head())
        assert out["code"].null_count() == 0, (b, out.head())
        assert cells.filter(~_outside_expr(b) & (pl.col("code") == EXTREME)).height == 0, b
        n += out.height
    unbounded = {b.metric_id for b in BOUNDS}
    stray = notes.filter((pl.col("code") == EXTREME) & ~pl.col("metric_id").is_in(unbounded))
    assert stray.height == 0
    assert NoteCode.EXTREME_VALUE in NON_NULL_NOTE_CODES  # value+info: a real value, never null
    return n


def test_whole_synthetic_snapshot(tmp_path: Path) -> None:
    reg = load_registry(treat_all_as_live=True)
    db = tmp_path / "synthetic.duckdb"
    write_build(generate(2000, 7, reg), reg, db)
    with duckdb.connect(str(db), read_only=True) as con:
        snapshot = read_sql(con, "SELECT * FROM metrics_snapshot")
        notes = read_sql(con, "SELECT * FROM metric_notes")
    assert _check_snapshot(snapshot, notes) > 100  # the synthetic model has real outliers


def test_whole_fixture_snapshot(fixture_build: tuple[MetricsOutput, pl.DataFrame]) -> None:
    """The real path: run_metrics over the committed SEC fixtures."""
    out, _ = fixture_build
    _check_snapshot(out.snapshot, out.notes)
