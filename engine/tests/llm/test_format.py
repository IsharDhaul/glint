"""Python and TypeScript format every value the same way (PLAN.md §4.5, "figures written once").

The table in `tests/fixtures/llm/format_parity.json` was produced by `web/src/lib/format.ts`;
`web/src/lib/format.parity.test.ts` checks format.ts against the same table, so a change to either
formatter that the other doesn't copy fails one of the two tests.
"""

import json
import math
from collections.abc import Callable
from pathlib import Path
from typing import Any, cast

import pytest

from glint.contracts.enums import Unit
from glint.llm import format as f

TABLE = Path(__file__).parents[1] / "fixtures" / "llm" / "format_parity.json"


def _metric(d: dict[str, str], v: Any) -> str:
    return f.format_metric(d["id"], Unit(d["unit"]), v)


def _gap(unit: str, gap: float) -> str:
    return f.format_gap(Unit(unit), gap)


def _value(unit: str, v: Any) -> str:
    return f.format_value(Unit(unit), v)


FUNCTIONS: dict[str, Callable[..., str]] = {
    "formatCount": f.format_count,
    "formatUsd": f.format_usd,
    "formatUsdShort": f.format_usd_short,
    "formatFrac": f.format_frac,
    "formatPp": f.format_pp,
    "formatMultiple": f.format_multiple,
    "formatDays": f.format_days,
    "formatScore": f.format_score,
    "formatBool": f.format_bool,
    "formatGap": _gap,
    "formatPercentilePoints": f.format_percentile_points,
    "formatPrice": f.format_price,
    "formatPercentile": f.format_percentile,
    "describePercentile": f.describe_percentile,
    "formatMetric": _metric,
    "formatValue": _value,
    "formatDate": f.format_date,
    "formatFiscalYearEnd": f.format_fiscal_year_end,
    "formatDateTimeEt": f.format_datetime_et,
}


def _decode(a: object) -> object:
    if isinstance(a, dict) and "special" in a:
        special = str(cast(dict[str, object], a)["special"])
        return float(special.replace("Infinity", "inf"))
    return cast(object, a)


CASES: list[dict[str, Any]] = json.loads(TABLE.read_text())["cases"]


def test_every_formatter_is_in_the_table() -> None:
    assert {c["fn"] for c in CASES} == set(FUNCTIONS)


@pytest.mark.parametrize("case", CASES, ids=[f"{c['fn']}{c['args']}" for c in CASES])
def test_python_matches_format_ts(case: dict[str, Any]) -> None:
    got = FUNCTIONS[case["fn"]](*map(_decode, case["args"]))
    assert got == case["out"]


def test_special_values_decode() -> None:
    nan = _decode({"special": "NaN"})
    assert isinstance(nan, float) and math.isnan(nan)
    assert _decode({"special": "-Infinity"}) == -math.inf
