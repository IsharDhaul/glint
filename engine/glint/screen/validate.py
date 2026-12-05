"""Semantic validation on top of the pydantic model (step 1).

The contract's `validate_against_registry` covers ids, liveness, comparator/unit and value
types. This adds the rules the engine needs before it compiles anything, and the warnings that
don't block a screen (a ROIC threshold of `15` is almost certainly meant as 15%).

Messages are in the user's terms (WT-19): a filter is named by its metric's label ("ROIC
filter"), never by its path (`filters.children.1`), and values are shown in the units the UI
shows (15.0%, +2.0 pp). The machine path stays on `ScreenIssue.path` and the error's `path`.
"""

from itertools import pairwise

from glint.contracts.enums import Better, Unit
from glint.contracts.metrics import MetricRegistry
from glint.contracts.screen import (
    NUMERIC_CMPS,
    SPECIAL_COLUMNS,
    VS_MEDIAN_CMPS,
    Comparator,
    Condition,
    FilterValue,
    Group,
    RankMethod,
    Screen,
    ScreenIssue,
    Within,
    validate_against_registry,
)
from glint.core.errors import ContractError
from glint.metrics.explain import fmt_value

# A `frac` or `pp` threshold above this in absolute value is probably a whole-number percent.
FRACTION_WARN_ABS = 2

RANK_SCORE = "rank_score"
assert RANK_SCORE in SPECIAL_COLUMNS
_FRACTION_UNITS = frozenset({Unit.FRAC, Unit.PP})
_FRACTION_CMPS = NUMERIC_CMPS | VS_MEDIAN_CMPS | {Comparator.BETWEEN}


class InvalidScreenError(ContractError):
    """The screen is well-formed JSON but can't run against this registry (422)."""

    code = "INVALID_SCREEN"

    def __init__(self, issues: list[ScreenIssue], where: str | None = None) -> None:
        """`where`: the first issue's location in words (see `describe`)."""
        first = issues[0]
        more = f" (+{len(issues) - 1} more)" if len(issues) > 1 else ""
        prefix = f"{where}: " if where else ""
        super().__init__(f"{prefix}{first.message}{more}")
        self.issues = issues


def label(field: str, registry: MetricRegistry) -> str:
    """What the UI calls a metric or column: its registry name, else the id in words."""
    m = registry.get(field)
    if m is not None:
        return m.name
    return field.replace("_", " ").capitalize()


def _node(group: Group, path: list[str | int]) -> Group | Condition | None:
    """The group or condition at `path` (relative to `group`), if the path reaches one."""
    node: Group | Condition = group
    for key, nxt in pairwise(path):
        if key == "children" and isinstance(nxt, int) and isinstance(node, Group):
            if not 0 <= nxt < len(node.children):
                return None
            node = node.children[nxt]
    return node


def _filter_name(screen: Screen, cond: Condition, registry: MetricRegistry) -> str:
    name = f"{label(cond.metric, registry)} filter"
    same = [c for _, c in _leaves(screen.filters, []) if c.metric == cond.metric]
    if len(same) > 1:  # two ROIC filters: say which, in the order the UI lists them
        name += f" #{next(i for i, c in enumerate(same, 1) if c is cond)}"
    return name


def describe(path: list[str | int], screen: Screen, registry: MetricRegistry) -> str:
    """A screen location in words: "ROIC filter", "rank factor Earnings yield", "Exchanges"."""
    head = path[0] if path else ""
    if head == "filters":
        node = _node(screen.filters, path[1:])
        if isinstance(node, Condition):
            return _filter_name(screen, node, registry)
        return "a filter group" if len(path) > 1 else "Filters"
    if head == "rank":
        if len(path) >= 3 and path[1] == "factors" and isinstance(path[2], int) and screen.rank:
            factors = screen.rank.factors
            if 0 <= path[2] < len(factors):
                return f"rank factor {label(factors[path[2]].metric, registry)}"
        return "Ranking"
    if head == "columns" and len(path) > 1 and isinstance(path[1], int):
        if 0 <= path[1] < len(screen.columns):
            return f"column {label(screen.columns[path[1]], registry)}"
        return "Columns"
    if head == "sort":
        return "Sort order"
    if head == "universe" and len(path) > 1:
        return label(str(path[1]), registry)
    return " ".join(str(p).replace("_", " ") for p in path).capitalize() or "Screen"


def _leaves(group: Group, path: list[str | int]) -> list[tuple[list[str | int], Condition]]:
    out: list[tuple[list[str | int], Condition]] = []
    for i, child in enumerate(group.children):
        child_path = [*path, "children", i]
        if isinstance(child, Group):
            out.extend(_leaves(child, child_path))
        else:
            out.append((child_path, child))
    return out


def _universe_issues(screen: Screen) -> list[ScreenIssue]:
    if not screen.universe.exchanges:
        # An empty list would silently empty the universe (an empty sectors_include means
        # "all sectors", so "none" here would read inconsistently).
        return [ScreenIssue(path=["universe", "exchanges"], message="pick at least one exchange")]
    return []


def _rank_issues(screen: Screen, registry: MetricRegistry) -> list[ScreenIssue]:
    if screen.rank is None:
        if RANK_SCORE in screen.columns:
            i = screen.columns.index(RANK_SCORE)
            return [ScreenIssue(path=["columns", i], message="add a ranking to show this column")]
        return []
    issues: list[ScreenIssue] = []
    if screen.rank.method is RankMethod.RANK_SUM and screen.rank.within is Within.SECTOR:
        # Ordinal ranks within sectors aren't comparable across sectors of different sizes
        # (a 9-company sector can't rank worse than 9). Percentiles are; use those.
        issues.append(
            ScreenIssue(
                path=["rank", "within"],
                message="sums of ranks aren't comparable across sectors of different "
                "sizes; rank by average percentile to rank within each sector",
            )
        )
    seen: set[str] = set()
    for i, f in enumerate(screen.rank.factors):
        path: list[str | int] = ["rank", "factors", i, "metric"]
        if f.metric in seen:
            issues.append(ScreenIssue(path=path, message="this metric is already a rank factor"))
        seen.add(f.metric)
        m = registry.get(f.metric)
        if m is not None and m.better is Better.NEUTRAL:
            issues.append(
                ScreenIssue(
                    path=path,
                    message=f"{m.name} has no better direction (higher is neither better nor "
                    "worse), so it can't be a rank factor",
                )
            )
    return issues


def _fraction_warnings(screen: Screen, registry: MetricRegistry) -> list[str]:
    warnings: list[str] = []
    for path, cond in _leaves(screen.filters, ["filters"]):
        m = registry.get(cond.metric)
        if m is None or m.unit not in _FRACTION_UNITS or cond.cmp not in _FRACTION_CMPS:
            continue
        values = cond.value if isinstance(cond.value, list) else [cond.value]
        if any(isinstance(v, int | float) and abs(v) > FRACTION_WARN_ABS for v in values):
            warnings.append(
                f"{describe(path, screen, registry)}: the threshold is "
                f"{_shown(cond.value, m.unit)}, which is unusually large; did you mean "
                f"{_shown(_hundredth(cond.value), m.unit)}?"
            )
    return warnings


def _hundredth(value: FilterValue) -> FilterValue:
    """A value past the warning limit read as a whole-number percent (15 → 0.15); the other
    end of a range is left alone ([0.2, 40] → [0.2, 0.4])."""
    if isinstance(value, list):
        return [_hundredth(v) for v in value]  # pyright: ignore[reportReturnType]
    if isinstance(value, int | float) and not isinstance(value, bool):
        return value / 100 if abs(value) > FRACTION_WARN_ABS else value
    return value


def _shown(value: FilterValue, unit: Unit) -> str:
    """A threshold as the UI shows it: 15.0%, +2.0 pp; a range as "15.0% to 30.0%"."""
    if isinstance(value, list):
        return " to ".join(_shown(v, unit) for v in value)  # pyright: ignore[reportArgumentType]
    return fmt_value(value, unit)


def check_screen(screen: Screen, registry: MetricRegistry) -> list[str]:
    """Raise InvalidScreenError if the screen can't run; otherwise return its warnings."""
    issues = (
        validate_against_registry(screen, registry)
        + _universe_issues(screen)
        + _rank_issues(screen, registry)
    )
    if issues:
        raise InvalidScreenError(issues, describe(list(issues[0].path), screen, registry))
    return _fraction_warnings(screen, registry)
