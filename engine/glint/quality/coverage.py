"""Coverage (WT-19 step 4): per metric, the share of the default universe with a value.

Default universe as in §2.3 and `glint audit`: listed on a default exchange, an operating
company, with XBRL facts. The denominator is every such company in the build's snapshot, so a
metric that is n/m for banks or missing for a filer counts against coverage: it answers "how
much of the screen can this column see", not "how often is it computed when it applies".
Coverage is a fraction (0.83), rounded to 4 places; null when the default universe is empty.
"""

from collections.abc import Iterable

import duckdb

from glint.contracts.enums import DEFAULT_EXCHANGES, Kind
from glint.contracts.metrics import MetricDefinition, MetricRegistry

DIGITS = 4

# The SQL twin of `glint.quality.cli.default_universe`. A synthetic build's companies are all
# kind `synthetic` (a kind no real build has); they stand in for operating companies here.
DEFAULT_UNIVERSE_SQL = (
    "list_contains($exchanges, exchange) AND list_contains($kinds, kind) AND has_facts"
)
KINDS = (Kind.OPERATING, Kind.SYNTHETIC)


def universe_params() -> dict[str, object]:
    return {"exchanges": [e.value for e in DEFAULT_EXCHANGES], "kinds": [k.value for k in KINDS]}


def coverage(con: duckdb.DuckDBPyConnection, metric_ids: Iterable[str]) -> dict[str, float | None]:
    """Share of the default universe with a non-null value, for each id that is a snapshot
    column. An id the snapshot does not have is left out (the caller keeps it null)."""
    columns = {r[0] for r in con.execute("DESCRIBE metrics_snapshot").fetchall()}
    ids = [i for i in metric_ids if i in columns]
    # Ids are snapshot column names (checked above), so quoting them into the SQL is safe.
    counts = "".join(f', count("{i}")' for i in ids)
    row = con.execute(
        f"SELECT count(*){counts} FROM metrics_snapshot WHERE {DEFAULT_UNIVERSE_SQL}",
        universe_params(),
    ).fetchone()
    assert row is not None
    total, values = int(row[0]), row[1:]
    return {i: (_share(int(n), total) if total else None) for i, n in zip(ids, values, strict=True)}


def _share(n: int, total: int) -> float:
    """n / total rounded, but never 1.0 unless every company has a value, nor 0.0 unless none
    does: "full coverage" is a claim, not a rounding."""
    step = 10.0**-DIGITS
    return min(max(round(n / total, DIGITS), step if n else 0.0), 1.0 - step if n < total else 1.0)


def with_coverage(
    con: duckdb.DuckDBPyConnection, metrics: list[MetricDefinition]
) -> list[MetricDefinition]:
    """The definitions with `coverage` filled from this build (copies; the registry is kept)."""
    shares = coverage(con, [m.id for m in metrics])
    return [m.model_copy(update={"coverage": shares.get(m.id)}) for m in metrics]


def registry_coverage(
    con: duckdb.DuckDBPyConnection, registry: MetricRegistry
) -> list[MetricDefinition]:
    """Live metrics in registry order, with coverage."""
    return with_coverage(con, list(registry.live()))
