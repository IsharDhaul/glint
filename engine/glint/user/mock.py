"""Saved screens and watchlists for mock mode (WT-51): `web/mocks/saved.json`.

`glint fixtures synthetic` calls `export_mocks`. Three presets are saved as screens and run four
times, oldest first, so each has a run history with companies joining and leaving. The synthetic
build is one moment in time, so the three earlier "builds" are made here: a private copy of the
build with a few companies' metrics moved across a filter's threshold, then moved back step by
step until the copy is the real build again. The engine does the rest: every run, every count
and every diff (with the filter responsible) is `glint.user.runs` evaluating that copy, exactly
as the API does on a new build. Nothing here decides who passes.

The planted values are synthetic history for synthetic companies, shown in mock mode under its
"Synthetic data" banner. The companies moved are among those the web mocks ship, so their
tickers open. Ids and stamps are fixed, so regenerating the file changes nothing.
"""

import shutil
import tempfile
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import duckdb
import orjson

from glint.contracts.api import (
    SavedScreen,
    SavedScreenListResponse,
    ScreenRunDiff,
    ScreenRunDiffResponse,
    ScreenRunListResponse,
    ScreenRunSummary,
    Watchlist,
    WatchlistItem,
    WatchlistListResponse,
)
from glint.contracts.metrics import MetricRegistry
from glint.contracts.screen import Screen
from glint.core.settings import REPO_ROOT
from glint.user.db import UserDatabase
from glint.user.repos import SavedScreens, ScreenRuns
from glint.user.runs import Evaluation, evaluate

MOCK_FILE = "saved.json"
PRESETS = ("quality-compounders", "dilution-watch", "cash-rich-smallcaps")
EARLIER = 3  # runs before the one on the real build
WEEK = timedelta(days=7)
SIMPLE = {"gte", "gt", "lte", "lt"}
# Per earlier build: how many companies to move in (they leave later) and out (they join later).
MOVES = ((1, 2), (2, 1), (1, 1))

WATCHLISTS: tuple[tuple[str, int, str | None], ...] = (
    ("Fund candidates", 5, "Sample note: check the next filing before proposing it."),
    ("Waiting for a better price", 3, None),
)


def preset(name: str) -> tuple[str, Screen]:
    body = orjson.loads((REPO_ROOT / "config" / "presets" / f"{name}.json").read_bytes())
    return str(body["name"]), Screen.model_validate(body["screen"])


def _across(cmp: str, threshold: float, *, passing: bool) -> float:
    """A value just on one side of a threshold."""
    step = max(abs(threshold) * 0.08, 0.01)
    up = cmp in {"gte", "gt"}
    return round(threshold + step if up == passing else threshold - step, 6)


Move = tuple[str, str, float]  # cik, metric, planted value


def _moves(ev: Evaluation, shipped: set[str], used: set[str], n_in: int, n_out: int) -> list[Move]:
    """Companies to move across one filter for an earlier build: `n_in` that fail one plain
    filter today (planted to pass: they will be seen leaving) and `n_out` that pass today
    (planted to fail: they will be seen joining)."""
    leaves: dict[str, dict[str, Any]] = ev.detail["leaves"]
    simple = {
        k: lf
        for k, lf in leaves.items()
        if lf["cmp"] in SIMPLE and isinstance(lf.get("threshold"), int | float)
    }
    rows = sorted(ev.detail["rows"].items(), key=lambda kv: kv[1]["t"])
    out: list[Move] = []
    took_in = took_out = 0
    for cik, row in rows:
        if row["t"] not in shipped or cik in used:
            continue
        failing: dict[str, int] = row.get("f", {})
        if failing and took_in < n_in and len(failing) == 1:
            leaf = simple.get(str(next(iter(failing.values()))))
            if leaf is None or row["x"][str(next(iter(failing.values())))][1] is None:
                continue
            out.append((cik, leaf["metric"], _across(leaf["cmp"], leaf["threshold"], passing=True)))
            used.add(cik)
            took_in += 1
        elif not failing and took_out < n_out and simple:
            keys = sorted(simple, key=int)
            leaf = simple[keys[took_out % len(keys)]]
            out.append(
                (cik, leaf["metric"], _across(leaf["cmp"], leaf["threshold"], passing=False))
            )
            used.add(cik)
            took_out += 1
        if took_in == n_in and took_out == n_out:
            break
    return out


def _summary(run_id: str, ev_build: str, at: datetime, row: Any) -> ScreenRunSummary:
    return ScreenRunSummary(
        id=run_id,
        build_id=ev_build,
        run_at=at,
        universe_count=int(row.counts_json["universe"]),
        total=int(row.counts_json["total"]),
        tickers=sorted(row.tickers_json),
    )


def responses(
    build_db: Path, build_id: str, as_of: datetime, tickers: list[str], registry: MetricRegistry
) -> dict[str, Any]:
    """`tickers` are the companies the web mocks ship, in build order."""
    shipped = set(tickers)
    screens = [preset(p) for p in PRESETS]
    with tempfile.TemporaryDirectory(prefix="glint-saved-mock-") as tmp:
        copy = Path(tmp) / "copy.duckdb"
        shutil.copy(build_db, copy)
        user_db = UserDatabase(Path(tmp) / "user.sqlite")
        owner = user_db.ensure().id
        with duckdb.connect(str(copy)) as con, closing(user_db.connect()) as ucon:
            repo, runs = SavedScreens(ucon, owner), ScreenRuns(ucon, owner)
            saved = [repo.create(name, s.model_dump(mode="json")) for name, s in screens]
            today = [evaluate(con, s, registry, build_id) for _, s in screens]

            # Plan every earlier build's moves against today's truth, then plant them all.
            used: set[str] = set()
            plan: list[list[Move]] = []
            for n_in, n_out in MOVES[:EARLIER]:
                step: list[Move] = []
                for ev in today:
                    step += _moves(ev, shipped, used, n_in, n_out)
                plan.append(step)
            original: dict[tuple[str, str], Any] = {}
            for step in plan:
                for cik, metric, value in step:
                    found = con.execute(
                        f'SELECT "{metric}" FROM metrics_snapshot WHERE cik = ?', [cik]
                    ).fetchone()
                    original[cik, metric] = found[0] if found else None
                    con.execute(
                        f'UPDATE metrics_snapshot SET "{metric}" = ? WHERE cik = ?', [value, cik]
                    )

            # Oldest first: run, then undo that build's moves, until the copy is the real build.
            for age in range(EARLIER, -1, -1):
                bid = build_id if age == 0 else f"{build_id}-{age}w"
                for row, (_, screen) in zip(saved, screens, strict=True):
                    runs.record(row.id, evaluate(con, screen, registry, bid))
                if age > 0:
                    for cik, metric, _ in plan[age - 1]:
                        con.execute(
                            f'UPDATE metrics_snapshot SET "{metric}" = ? WHERE cik = ?',
                            [original[cik, metric], cik],
                        )

            listed: list[SavedScreen] = []
            run_lists: dict[str, Any] = {}
            diffs: dict[str, Any] = {}
            for n, (row, (name, screen)) in enumerate(zip(saved, screens, strict=True), 1):
                sid = f"mock-screen-{n}"
                history = runs.all(row.id)  # newest first
                summaries = [
                    _summary(f"{sid}-run-{len(history) - i}", r.build_id, as_of - WEEK * i, r)
                    for i, r in enumerate(history)
                ]
                listed.append(
                    SavedScreen(
                        id=sid,
                        name=name,
                        screen=screen,
                        created=as_of - WEEK * EARLIER,
                        updated=as_of - WEEK * EARLIER,
                        last_run=summaries[0],
                    )
                )
                run_lists[sid] = ScreenRunListResponse(
                    build_id=build_id, screen_id=sid, runs=summaries
                ).model_dump(mode="json")
                assert history[0].diff_json is not None
                diff = ScreenRunDiff.model_validate({**history[0].diff_json, "screen_id": sid})
                diffs[sid] = ScreenRunDiffResponse(build_id=build_id, diff=diff).model_dump(
                    mode="json"
                )

    watchlists: list[Watchlist] = []
    start = 0
    for n, (name, size, note) in enumerate(WATCHLISTS, 1):
        picked = tickers[start : start + size]
        start += size
        watchlists.append(
            Watchlist(
                id=f"mock-watchlist-{n}",
                name=name,
                created=as_of - WEEK * EARLIER,
                items=[
                    WatchlistItem(
                        ticker=t,
                        note=note if i == 0 else None,
                        added_at=as_of - WEEK * (EARLIER - min(i, EARLIER)),
                    )
                    for i, t in enumerate(picked)
                ],
            )
        )
    return {
        "screens": SavedScreenListResponse(build_id=build_id, screens=listed).model_dump(
            mode="json"
        ),
        "runs": run_lists,
        "diffs": diffs,
        "watchlists": WatchlistListResponse(build_id=build_id, watchlists=watchlists).model_dump(
            mode="json"
        ),
    }


def export_mocks(
    build_db: Path,
    build_id: str,
    as_of: datetime,
    tickers: list[str],
    *,
    registry: MetricRegistry,
    out: Path,
) -> None:
    out.mkdir(parents=True, exist_ok=True)
    body = responses(build_db, build_id, as_of, tickers, registry)
    (out / MOCK_FILE).write_bytes(
        orjson.dumps(body, option=orjson.OPT_INDENT_2 | orjson.OPT_SORT_KEYS) + b"\n"
    )
