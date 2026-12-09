"""Run history and "entered and left since the last run" for saved screens (WT-12 steps 4–5).

`evaluate` runs a saved screen over every universe row of one build (read-only) and keeps, per
company, what the next diff will need:

- a company that passes: the value and threshold of every condition, so if it leaves, the diff
  can show what the failing filter read *before*;
- a company that fails: for each failing top-level filter, the condition that decides it and
  its value and threshold, so if it enters, the diff can show what held it back *before*.

`diff` compares two evaluations of the same screen (same membership hash) by CIK, so a ticker
change isn't an exit plus an entry. Every number in a diff is a value the screen engine read
from a build; nothing is recomputed or estimated here. A null value carries the build's own
reason (principle 3).

No function here touches user.sqlite: `glint.user.repos.ScreenRuns` stores what these return.
"""

import hashlib
import re
from dataclasses import dataclass
from typing import Any

import duckdb
import orjson

from glint.contracts.enums import NoteCode
from glint.contracts.metrics import MetricRegistry
from glint.contracts.screen import (
    PCT_RANK_CMPS,
    VS_MEDIAN_CMPS,
    Condition,
    Group,
    LogicOp,
    Screen,
)
from glint.screen.compile import CompiledScreen, Leaf, compile_screen
from glint.screen.config import ScreenConfig, load_screen_config
from glint.screen.engine import rank_scores
from glint.screen.labels import node_label
from glint.screen.validate import check_screen

DETAIL_VERSION = 1
RANKED_VERSION = 1
_PARAM_RE = re.compile(r"\$(p\d+)\b")

Row = dict[str, Any]
Side = dict[str, Any]  # FilterSide's shape: passed, value, threshold, note
Detail = dict[str, Any]


def membership_hash(screen: Screen) -> str:
    """What decides who passes: the DSL version, the universe and the filters. Columns, sort,
    rank, limit and name don't change membership, so editing them keeps runs comparable."""
    core = screen.model_dump(mode="json", include={"dsl_version", "universe", "filters"})
    return hashlib.sha256(orjson.dumps(core, option=orjson.OPT_SORT_KEYS)).hexdigest()


@dataclass(frozen=True)
class Evaluation:
    build_id: str
    screen_hash: str
    tickers: list[str]  # every passing ticker, sorted
    universe_count: int
    detail: Detail
    # rank order (USER_SCHEMA_VERSION 3): see `ranked_order`; None only for hand-made evaluations
    ranked: dict[str, Any] | None = None


# --- evaluating one build ------------------------------------------------------------------------


def _bound(sql: str, params: dict[str, Any]) -> dict[str, Any]:
    used = set(_PARAM_RE.findall(sql))
    return {k: v for k, v in params.items() if k in used}


def _leaf_count(node: Condition | Group) -> int:
    return 1 if isinstance(node, Condition) else sum(_leaf_count(c) for c in node.children)


def _split(node: Group, leaves: list[Leaf]) -> list[tuple[Condition | Group, list[Leaf]]]:
    out: list[tuple[Condition | Group, list[Leaf]]] = []
    i = 0
    for child in node.children:
        n = _leaf_count(child)
        out.append((child, leaves[i : i + n]))
        i += n
    return out


def _node_ok(node: Condition | Group, leaves: list[Leaf], row: Row) -> bool:
    if isinstance(node, Condition):
        return bool(row[f"l{leaves[0].index}_ok"])
    results = [_node_ok(child, sub, row) for child, sub in _split(node, leaves)]
    return all(results) if node.op is LogicOp.AND else any(results)


def deciding_leaf(node: Condition | Group, leaves: list[Leaf], row: Row) -> Leaf:
    """For a failed filter, the condition that explains it, chosen as the screen engine's near
    misses choose it: OR reports its closest child, AND its furthest failing child (an unknown
    distance counts as furthest)."""
    if isinstance(node, Condition):
        return leaves[0]
    failing: list[tuple[Leaf, float | None]] = []
    for child, sub in _split(node, leaves):
        if _node_ok(child, sub, row):
            continue
        leaf = deciding_leaf(child, sub, row)
        d = row[f"l{leaf.index}_d"]
        failing.append((leaf, None if d is None else float(d)))
    if node.op is LogicOp.OR:
        known = [t for t in failing if t[1] is not None]
        return (min(known, key=lambda t: t[1] or 0.0) if known else failing[0])[0]
    unknown = [t for t in failing if t[1] is None]
    return (unknown[0] if unknown else max(failing, key=lambda t: t[1] or 0.0))[0]


def _cell(value: Any) -> Any:
    return value if value is None or isinstance(value, bool | str) else float(value)


def _value_threshold(leaf: Leaf, row: Row) -> tuple[Any, Any]:
    """As the near misses report it: a percentile filter compares the company's percentile with
    the threshold; a vs-median filter compares the raw value with the value the median implies."""
    cond = leaf.cond
    if cond.cmp in PCT_RANK_CMPS:
        return _cell(row[f"l{leaf.index}_v"]), cond.value
    if cond.cmp in VS_MEDIAN_CMPS:
        return _cell(row[cond.metric]), _cell(row[f"l{leaf.index}_t"])
    threshold = list(cond.value) if isinstance(cond.value, list) else cond.value
    return _cell(row[cond.metric]), threshold


def _null_note(
    leaf: Leaf, row: Row, stored: dict[tuple[str, str], tuple[str, str]], config: ScreenConfig
) -> dict[str, str]:
    """Why a compared value is null: the metric's own reason from the build, a small sector, or
    a sector median ≤ 0 under a vs-median filter (the screen engine's three cases)."""
    metric = leaf.cond.metric
    if row[metric] is None:
        code, message = stored.get(
            (row["cik"], metric),
            (NoteCode.MISSING_INPUT.value, f"{metric} is missing; no reason recorded."),
        )
        return {"code": code, "message": message}
    if row.get(f"sp_{metric}"):
        return {
            "code": NoteCode.SMALL_PEER_GROUP.value,
            "message": f"Fewer than {config.small_peer_group_min} {metric} values in "
            f"{row['sector']}: no sector percentile or median.",
        }
    return {
        "code": NoteCode.NEGATIVE_DENOMINATOR.value,
        "message": f"{row['sector']} median {metric} is ≤ 0: a ratio to it isn't meaningful.",
    }


def _stored_notes(
    con: duckdb.DuckDBPyConnection, pairs: set[tuple[str, str]]
) -> dict[tuple[str, str], tuple[str, str]]:
    if not pairs:
        return {}
    ciks = sorted({c for c, _ in pairs})
    metrics = sorted({m for _, m in pairs})
    rows = con.execute(
        "SELECT cik, metric_id, code, message FROM metric_notes "
        "WHERE list_contains($ciks, cik) AND list_contains($metrics, metric_id)",
        {"ciks": ciks, "metrics": metrics},
    ).fetchall()
    return {(r[0], r[1]): (r[2], r[3]) for r in rows}


def _rows(con: duckdb.DuckDBPyConnection, compiled: CompiledScreen) -> list[Row]:
    cur = con.execute(compiled.sql, _bound(compiled.sql, compiled.params))
    return [dict(zip(compiled.row_columns, r, strict=True)) for r in cur.fetchall()]


def _leaf_detail(leaf: Leaf) -> dict[str, Any]:
    out: dict[str, Any] = {"step": leaf.step + 1, "metric": leaf.cond.metric}
    out["cmp"] = leaf.cond.cmp.value
    if leaf.cond.cmp not in VS_MEDIAN_CMPS:  # the same for every row: stored once
        value = leaf.cond.value
        out["threshold"] = list(value) if isinstance(value, list) else value
    return out


def evaluate(
    con: duckdb.DuckDBPyConnection,
    screen: Screen,
    registry: MetricRegistry,
    build_id: str,
    config: ScreenConfig | None = None,
) -> Evaluation:
    """Run `screen` over every universe row of the build behind `con` (read-only).

    Raises `InvalidScreenError` when the screen doesn't fit this build's registry."""
    config = config or load_screen_config()
    check_screen(screen, registry)  # raises InvalidScreenError, as run_screen does
    compiled = compile_screen(screen, registry, config)
    rows = _rows(con, compiled)
    leaves_by_step = {
        step.index: [lf for lf in compiled.leaves if lf.step == step.index - 1]
        for step in compiled.steps
    }

    kept: dict[str, tuple[Row, dict[int, int], list[Leaf]]] = {}
    for row in rows:
        failing: dict[int, int] = {}
        for step in compiled.steps:
            if not row[f"s{step.index}_ok"]:
                leaf = deciding_leaf(step.node, leaves_by_step[step.index], row)
                failing[step.index] = leaf.index
        if failing:
            wanted = [lf for lf in compiled.leaves if lf.index in set(failing.values())]
        else:
            wanted = list(compiled.leaves)
        kept[row["cik"]] = (row, failing, wanted)

    null_pairs = {
        (cik, lf.cond.metric)
        for cik, (row, _, wanted) in kept.items()
        for lf in wanted
        if row[lf.cond.metric] is None or row[f"l{lf.index}_v"] is None
    }
    stored = _stored_notes(con, null_pairs)

    detail_rows: dict[str, Any] = {}
    notes: list[dict[str, str]] = []  # each distinct null reason once; entries hold its index
    note_index: dict[tuple[str, str], int] = {}
    for cik, (row, failing, wanted) in kept.items():
        values: dict[str, Any] = {}
        for lf in wanted:
            value, threshold = _value_threshold(lf, row)
            # [passed, value], the threshold only where it varies by row (vs-median; others
            # are stored once under "leaves"), then the null reason when there's no value.
            entry: list[Any] = [bool(row[f"l{lf.index}_ok"]), value]
            if lf.cond.cmp in VS_MEDIAN_CMPS:
                entry.append(threshold)
            if value is None or row[f"l{lf.index}_v"] is None:  # the engine's rule
                note = _null_note(lf, row, stored, config)
                key = (note["code"], note["message"])
                if key not in note_index:
                    note_index[key] = len(notes)
                    notes.append(note)
                entry.append(note_index[key])
            values[str(lf.index)] = entry
        item: dict[str, Any] = {"t": row["ticker"], "n": row["name"], "x": values}
        if row.get("display_name") is not None:
            item["d"] = row["display_name"]
        if failing:
            item["f"] = {str(k): v for k, v in failing.items()}
        detail_rows[cik] = item

    detail: Detail = {
        "v": DETAIL_VERSION,
        "steps": [
            {"index": s.index, "path": s.path, "label": node_label(s.node, registry)}
            for s in compiled.steps
        ],
        "leaves": {str(lf.index): _leaf_detail(lf) for lf in compiled.leaves},
        "notes": notes,
        "rows": detail_rows,
    }
    passing = sorted(item["t"] for item in detail_rows.values() if "f" not in item)
    passing_rows = [row for row, failing, _ in kept.values() if not failing]
    return Evaluation(
        build_id=build_id,
        screen_hash=membership_hash(screen),
        tickers=passing,
        universe_count=len(rows),
        detail=detail,
        ranked=ranked_order(screen, compiled, passing_rows, config),
    )


def ranked_order(
    screen: Screen, compiled: CompiledScreen, passing: list[Row], config: ScreenConfig
) -> dict[str, Any]:
    """The run's rank order, as the screen's results rank it (`screen.engine.rank_scores`):
    every passing name with a rank score, best first. A screen without a rank block stores
    `ranked: false` and no rows; it has no rank to keep."""
    if screen.rank is None:
        return {"v": RANKED_VERSION, "ranked": False, "rows": []}
    scores, positions = rank_scores(screen, compiled, passing, config.float_tolerance)
    by_cik = {r["cik"]: r for r in passing}
    rows = [
        {"cik": cik, "ticker": by_cik[cik]["ticker"], "rank": pos, "score": scores[cik].score}
        for cik, pos in sorted(positions.items(), key=lambda kv: kv[1])
    ]
    return {"v": RANKED_VERSION, "ranked": True, "rows": rows}


# --- comparing two runs --------------------------------------------------------------------------


def _side(
    item: dict[str, Any] | None, index: str, leaf: dict[str, Any], notes: list[dict[str, str]]
) -> Side | None:
    if item is None:
        return None
    entry = item["x"].get(index)
    if entry is None:  # can't happen for the rows a diff asks about; say so rather than guess
        raise KeyError(f"run detail has no condition {index} for {item['t']}")
    rest: list[Any] = list(entry[2:])
    threshold = leaf["threshold"] if "threshold" in leaf else rest.pop(0)
    note: dict[str, str] | None = notes[int(rest.pop(0))] if rest else None
    return {"passed": entry[0], "value": entry[1], "threshold": threshold, "note": note}


def _changes(
    detail: Detail,
    previous: Detail,
    failing: dict[str, int],
    before: dict[str, Any] | None,
    after: dict[str, Any] | None,
) -> list[dict[str, Any]]:
    steps = {str(s["index"]): s for s in detail["steps"]}
    out: list[dict[str, Any]] = []
    for step_index, leaf_index in sorted(failing.items(), key=lambda kv: int(kv[0])):
        step, leaf = steps[step_index], detail["leaves"][str(leaf_index)]
        out.append(
            {
                "filter_path": step["path"],
                "label": step["label"],
                "metric": leaf["metric"],
                "cmp": leaf["cmp"],
                "before": _side(before, str(leaf_index), leaf, previous["notes"]),
                "after": _side(after, str(leaf_index), leaf, detail["notes"]),
            }
        )
    return out


def _passing(detail: Detail) -> dict[str, dict[str, Any]]:
    return {cik: item for cik, item in detail["rows"].items() if "f" not in item}


def _name(cik: str, *items: dict[str, Any] | None) -> str:
    """The name as the run recorded it (every row carries one; never a stand-in)."""
    for item in items:
        if item is not None and "n" in item:
            return str(item["n"])
    raise KeyError(f"run detail has no name for {cik}")


def _display_name(*items: dict[str, Any] | None) -> str | None:
    """The cleaned name as the run recorded it; None for runs stored before it was kept."""
    for item in items:
        if item is not None and item.get("d") is not None:
            return str(item["d"])
    return None


def diff(
    screen_id: str,
    current: Evaluation,
    previous: Evaluation | None,
    previous_run: tuple[str, str, list[str]] | None = None,
) -> dict[str, Any]:
    """The ScreenRunDiff between two runs, as a JSON-ready dict.

    `previous` is None on a first run (nothing to compare). When the previous run kept no
    detail, pass `previous_run` = (build_id, screen_hash, tickers) instead: entered and left
    are still exact, and each entry says the filter responsible wasn't recorded."""
    base: dict[str, Any] = {"screen_id": screen_id, "build_id": current.build_id}
    cur_rows = current.detail["rows"]
    cur_pass = _passing(current.detail)

    if previous is None:
        if previous_run is None:
            return base | {
                "previous_build_id": None, "comparable": True, "entered": [], "left": []
            }  # fmt: skip
        return base | _ticker_diff(current, *previous_run)

    if previous.screen_hash != current.screen_hash:
        prev_pass = _passing(previous.detail)
        note = (
            "The screen's filters or universe changed between these runs, so they aren't"
            " comparable."
        )
        entered_edit = [
            _entry(
                cik,
                item["t"],
                _name(cik, item),
                "screen_edited",
                display_name=_display_name(item),
                note=note,
            )
            for cik, item in sorted(cur_pass.items(), key=lambda kv: kv[1]["t"])
            if cik not in prev_pass
        ]
        left_edit = [
            _entry(
                cik,
                _ticker(cik, cur_rows, item),
                _name(cik, item),
                "screen_edited",
                display_name=_display_name(item),
                note=note,
            )
            for cik, item in sorted(prev_pass.items(), key=lambda kv: kv[1]["t"])
            if cik not in cur_pass
        ]
        return base | {
            "previous_build_id": previous.build_id,
            "comparable": False,
            "entered": entered_edit,
            "left": left_edit,
        }

    prev_rows = previous.detail["rows"]
    prev_pass = _passing(previous.detail)
    entered: list[dict[str, Any]] = []
    for cik in sorted(set(cur_pass) - set(prev_pass), key=lambda c: cur_pass[c]["t"]):
        after = cur_pass[cik]
        before = prev_rows.get(cik)
        if before is None:
            note = "Not in the previous build's universe."
            entered.append(
                _entry(
                    cik,
                    after["t"],
                    _name(cik, after),
                    "universe",
                    display_name=_display_name(after),
                    note=note,
                )
            )
            continue
        changes = _changes(current.detail, previous.detail, before["f"], before, after)
        entered.append(
            _entry(
                cik,
                after["t"],
                _name(cik, after),
                "filters",
                display_name=_display_name(after),
                changes=changes,
            )
        )

    left: list[dict[str, Any]] = []
    for cik in sorted(set(prev_pass) - set(cur_pass), key=lambda c: prev_pass[c]["t"]):
        before = prev_pass[cik]
        after = cur_rows.get(cik)
        ticker = after["t"] if after is not None else before["t"]
        if after is None:
            note = "Not in this build's universe."
            left.append(
                _entry(
                    cik,
                    ticker,
                    _name(cik, before),
                    "universe",
                    display_name=_display_name(before),
                    note=note,
                )
            )
            continue
        changes = _changes(current.detail, previous.detail, after["f"], before, after)
        left.append(
            _entry(
                cik,
                ticker,
                _name(cik, before),
                "filters",
                display_name=_display_name(before),
                changes=changes,
            )
        )

    return base | {
        "previous_build_id": previous.build_id,
        "comparable": True,
        "entered": entered,
        "left": left,
    }


def _entry(
    cik: str,
    ticker: str,
    name: str,
    cause: str,
    *,
    display_name: str | None = None,
    changes: list[dict[str, Any]] | None = None,
    note: str | None = None,
) -> dict[str, Any]:
    return {
        "cik": cik,
        "ticker": ticker,
        "name": name,
        "display_name": display_name,
        "cause": cause,
        "changes": changes or [],
        "note": note,
    }


def _ticker(cik: str, rows: dict[str, Any], fallback: dict[str, Any]) -> str:
    """The company's ticker in this build if it's still in the universe, else as it was."""
    return str(rows[cik]["t"]) if cik in rows else str(fallback["t"])


def _ticker_diff(
    current: Evaluation, build_id: str, screen_hash: str, previous_tickers: list[str]
) -> dict[str, Any]:
    """Against a run that kept only its tickers (no detail), matched by ticker, the one thing
    it recorded. A company that left and isn't in this build's universe has no CIK or name on
    record: they're empty strings with a note saying so, never a guess."""
    edited = bool(screen_hash) and screen_hash != current.screen_hash
    cause = "screen_edited" if edited else "not_recorded"
    note = (
        "The screen's filters or universe changed between these runs, so they aren't comparable."
        if edited
        else "The previous run kept no filter detail, so the filter responsible is unknown."
    )
    rows = current.detail["rows"]
    by_ticker = {item["t"]: cik for cik, item in rows.items()}
    prev_set, cur_set = set(previous_tickers), set(current.tickers)
    entered = [
        _entry(
            by_ticker[t],
            t,
            str(rows[by_ticker[t]]["n"]),
            cause,
            display_name=_display_name(rows[by_ticker[t]]),
            note=note,
        )
        for t in sorted(cur_set - prev_set)
    ]
    left: list[dict[str, Any]] = []
    for t in sorted(prev_set - cur_set):
        cik = by_ticker.get(t)
        if cik is None:
            gone = (
                f"{note} It isn't in this build's universe, and that run recorded no CIK or name."
            )
            left.append(_entry("", t, "", cause, note=gone))
        else:
            left.append(
                _entry(
                    cik,
                    t,
                    str(rows[cik]["n"]),
                    cause,
                    display_name=_display_name(rows[cik]),
                    note=note,
                )
            )
    return {
        "previous_build_id": build_id,
        "comparable": not edited,
        "entered": entered,
        "left": left,
    }
