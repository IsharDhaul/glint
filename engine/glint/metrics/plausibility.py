"""EXTREME_VALUE (WT-19): a real value outside its plausibility bounds says so. Never changes it.

Bounds live in `config/thresholds.yaml` `plausibility` (principle 8), parsed into
`Params.plausibility`. The rule runs once, after every metric is computed (`run_metrics`), so a
metric that reads another (`metric_in`) still sees its input's own note (DERIVED_INPUT,
INPUT_EXCLUDES) rather than this one.

A cell has one note (`metric_notes` is keyed by cik + metric id). EXTREME_VALUE beats the other
info notes on the same cell and keeps the one it displaces in its message, so nothing is lost:
"outside the usual range (-100.0% to 100.0%): check the inputs; also: uses derived input: …".
A null value is never extreme: its null reason stays.
"""

import math
from collections.abc import Iterable

import polars as pl

from glint.contracts.enums import NoteCode, Unit
from glint.contracts.metrics import MetricDefinition, MetricRegistry
from glint.core.errors import ContractError
from glint.metrics.explain import fmt_value
from glint.metrics.params import Bound

MESSAGE = "outside the usual range ({range}): check the inputs"
ALSO = "; also: "  # then the info note EXTREME_VALUE displaced on the same cell


def _metric(registry: MetricRegistry, metric_id: str) -> MetricDefinition:
    m = registry.get(metric_id)
    if m is None:
        raise ContractError(f"plausibility.{metric_id}: not a metric in config/metrics.yaml")
    return m


def check_bounds(bounds: Iterable[Bound], registry: MetricRegistry) -> None:
    """Every bound names a numeric metric in the registry (a typo would silently bound nothing)."""
    for b in bounds:
        if _metric(registry, b.metric_id).unit is Unit.BOOL:
            raise ContractError(f"plausibility.{b.metric_id}: a yes/no metric has no range")


def range_text(b: Bound, unit: Unit) -> str:
    """The bounds in the units the UI shows: "-100.0% to 100.0%", "at most 1,000.00x"."""
    if b.low is None:
        return f"at most {fmt_value(b.high, unit)}"
    if b.high is None:
        return f"at least {fmt_value(b.low, unit)}"
    return f"{fmt_value(b.low, unit)} to {fmt_value(b.high, unit)}"


def message(b: Bound, unit: Unit) -> str:
    return MESSAGE.format(range=range_text(b, unit))


def is_outside(b: Bound, x: float | None) -> bool:
    """The scalar form of `outside`, for builds written without polars (the synthetic build)."""
    if x is None or math.isnan(x):
        return False
    return (b.low is not None and x < b.low) or (b.high is not None and x > b.high)


def outside(b: Bound) -> pl.Expr:
    """True where the value is present and below `low` or above `high` (the bounds are inside).
    NaN is never flagged (no metric should emit one; if one does, "outside the usual range"
    would be the wrong message), matching `is_outside`."""
    v = pl.col(b.metric_id)
    cond = pl.lit(False)
    if b.low is not None:
        cond = cond | (v < b.low)
    if b.high is not None:
        cond = cond | (v > b.high)
    return v.is_not_null() & v.is_not_nan() & cond


def apply_plausibility(
    frame: pl.DataFrame, registry: MetricRegistry, bounds: Iterable[Bound]
) -> pl.DataFrame:
    """Set `<id>__code` to EXTREME_VALUE, with its message, on every value outside its bounds.
    The value columns are untouched."""
    exprs: list[pl.Expr] = []
    for b in bounds:
        if b.metric_id not in frame.columns:
            continue  # not computed in this frame (no metric function yet)
        code, msg = pl.col(f"{b.metric_id}__code"), pl.col(f"{b.metric_id}__msg")
        hit = outside(b)
        text = message(b, _metric(registry, b.metric_id).unit)
        note = (
            pl.when(code.is_not_null())
            .then(pl.concat_str(pl.lit(f"{text}{ALSO}"), pl.coalesce(msg, code)))
            .otherwise(pl.lit(text))
        )
        exprs += [
            pl.when(hit).then(pl.lit(NoteCode.EXTREME_VALUE.value)).otherwise(code)
            .alias(f"{b.metric_id}__code"),
            pl.when(hit).then(note).otherwise(msg).alias(f"{b.metric_id}__msg"),
        ]  # fmt: skip
    return frame.with_columns(exprs) if exprs else frame
