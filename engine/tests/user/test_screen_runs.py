"""ScreenRuns: one run per screen and build, the stored diff, detail retention, owner scoping."""

import dataclasses
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from pathlib import Path
from typing import Any

import pytest

from glint.user.db import UserDatabase, new_id, now_utc
from glint.user.repos import DETAIL_KEPT_RUNS, NotFoundError, SavedScreens, ScreenRuns
from glint.user.runs import Evaluation

STEPS = [{"index": 1, "path": ["filters", "children", 0], "label": "ROIC ≥ 15%"}]
LEAVES = {"0": {"step": 1, "metric": "roic", "cmp": "gte", "threshold": 0.15}}


def ev(build_id: str, roic: dict[str, float], screen_hash: str = "h1") -> Evaluation:
    """A hand-made evaluation of "ROIC ≥ 15%": cik -> roic (ticker = cik upper-cased)."""
    rows: dict[str, Any] = {}
    for cik, value in roic.items():
        ok = value >= 0.15
        rows[cik] = {"t": cik.upper(), "x": {"0": [ok, value]}}
        if ok:
            rows[cik]["n"] = f"{cik.upper()} Inc"
        else:
            rows[cik]["f"] = {"1": 0}
    detail = {"v": 1, "steps": STEPS, "leaves": LEAVES, "notes": [], "rows": rows}
    tickers = sorted(c.upper() for c, v in roic.items() if v >= 0.15)
    return Evaluation(build_id, screen_hash, tickers, len(roic), detail)


@pytest.fixture
def con(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    with closing(UserDatabase(tmp_path / "user.sqlite").connect()) as c:
        yield c


@pytest.fixture
def owner(con: sqlite3.Connection) -> str:
    return con.execute("SELECT id FROM owners WHERE is_local = 1").fetchone()[0]


@pytest.fixture
def screen_id(con: sqlite3.Connection, owner: str) -> str:
    return SavedScreens(con, owner).create("ROIC", {"filters": None}).id


def test_first_run_then_a_diff(con: sqlite3.Connection, owner: str, screen_id: str) -> None:
    runs = ScreenRuns(con, owner)
    first = runs.record(screen_id, ev("b1", {"aaa": 0.20, "bbb": 0.10}))
    assert first.tickers_json == ["AAA"] and first.counts_json == {"universe": 2, "total": 1}
    assert first.diff_json is not None and first.diff_json["previous_build_id"] is None
    second = runs.record(screen_id, ev("b2", {"aaa": 0.12, "bbb": 0.18}))
    d = second.diff_json
    assert d is not None and d["previous_build_id"] == "b1" and d["comparable"] is True
    [entered], [left] = d["entered"], d["left"]
    assert entered["ticker"] == "BBB" and entered["changes"][0]["before"]["value"] == 0.10
    assert entered["changes"][0]["after"]["value"] == 0.18
    assert left["ticker"] == "AAA" and left["changes"][0]["after"]["value"] == 0.12
    assert [r.build_id for r in runs.all(screen_id)] == ["b2", "b1"]


def test_same_build_same_screen_is_idempotent(
    con: sqlite3.Connection, owner: str, screen_id: str
) -> None:
    runs = ScreenRuns(con, owner)
    a = runs.record(screen_id, ev("b1", {"aaa": 0.2}))
    b = runs.record(screen_id, ev("b1", {"aaa": 0.2}))
    assert a == b and len(runs.all(screen_id)) == 1


def test_rerun_after_an_edit_replaces_that_builds_run(
    con: sqlite3.Connection, owner: str, screen_id: str
) -> None:
    runs = ScreenRuns(con, owner)
    runs.record(screen_id, ev("b1", {"aaa": 0.2, "bbb": 0.1}))
    runs.record(screen_id, ev("b2", {"aaa": 0.2, "bbb": 0.1}))
    edited = runs.record(screen_id, ev("b2", {"aaa": 0.2, "bbb": 0.1}, screen_hash="h2"))
    assert [r.build_id for r in runs.all(screen_id)] == ["b2", "b1"]
    assert edited.screen_hash == "h2"
    assert edited.diff_json is not None and edited.diff_json["comparable"] is False


def test_detail_is_kept_on_the_latest_runs_only(
    con: sqlite3.Connection, owner: str, screen_id: str
) -> None:
    runs = ScreenRuns(con, owner)
    for i in range(DETAIL_KEPT_RUNS + 2):
        runs.record(screen_id, ev(f"b{i}", {"aaa": 0.2 if i % 2 else 0.1}))
    kept = con.execute(
        "SELECT build_id, detail_json IS NOT NULL, diff_json IS NOT NULL FROM screen_runs"
        " ORDER BY run_at"
    ).fetchall()
    assert [tuple(r) for r in kept] == [
        ("b0", 0, 1), ("b1", 0, 1), ("b2", 1, 1), ("b3", 1, 1)
    ]  # fmt: skip


def test_a_previous_run_without_detail_still_gives_exact_sets(
    con: sqlite3.Connection, owner: str, screen_id: str
) -> None:
    """A run stored before USER_SCHEMA_VERSION 2 has no detail and an empty hash."""
    con.execute(
        "INSERT INTO screen_runs (id, owner_id, screen_id, build_id, tickers_json, counts_json,"
        " run_at) VALUES (?, ?, ?, 'old', '[\"AAA\", \"CCC\"]', '{}', ?)",
        (new_id(), owner, screen_id, now_utc()),
    )
    run = ScreenRuns(con, owner).record(screen_id, ev("b1", {"aaa": 0.2, "bbb": 0.3}))
    d = run.diff_json
    assert d is not None and d["previous_build_id"] == "old"
    assert [(e["ticker"], e["cause"]) for e in d["entered"]] == [("BBB", "not_recorded")]
    assert [(e["ticker"], e["cause"]) for e in d["left"]] == [("CCC", "not_recorded")]


def test_runs_are_owner_scoped(con: sqlite3.Connection, owner: str, screen_id: str) -> None:
    other = new_id()
    con.execute(
        "INSERT INTO owners (id, name, is_local, settings_json, created_at)"
        " VALUES (?, 'other', 0, '{}', ?)",
        (other, now_utc()),
    )
    ScreenRuns(con, owner).record(screen_id, ev("b1", {"aaa": 0.2}))
    theirs = ScreenRuns(con, other)
    for call in (
        lambda: theirs.all(screen_id),
        lambda: theirs.latest(screen_id),
        lambda: theirs.record(screen_id, ev("b2", {"aaa": 0.2})),
    ):
        with pytest.raises(NotFoundError):
            call()
    assert theirs.on_build(screen_id, "b1") is None
    assert len(ScreenRuns(con, owner).all(screen_id)) == 1


def test_a_screen_deleted_mid_run_is_not_found_not_an_integrity_error(
    con: sqlite3.Connection, owner: str, screen_id: str
) -> None:
    """Review fix: the API evaluates outside any lock; if a delete commits before the run is
    stored, record() says NotFound (the list skips it) instead of failing on the foreign key."""
    evaluation = ev("b1", {"aaa": 0.2})  # evaluated before the delete lands
    SavedScreens(con, owner).delete(screen_id, "ROIC")
    with pytest.raises(NotFoundError):
        ScreenRuns(con, owner).record(screen_id, evaluation)
    assert con.execute("SELECT count(*) FROM screen_runs").fetchone()[0] == 0


def test_a_run_stores_its_rank_order(con: sqlite3.Connection, owner: str, screen_id: str) -> None:
    """USER_SCHEMA_VERSION 3: ranked_json round-trips; a hand-made evaluation without one
    stores NULL, as a run from before v3 reads."""
    runs = ScreenRuns(con, owner)
    ranked = {"v": 1, "ranked": True, "rows": [{"cik": "aaa", "ticker": "AAA", "rank": 1,
                                                "score": 0.9}]}  # fmt: skip
    plain = ev("b1", {"aaa": 0.20})
    first = runs.record(screen_id, dataclasses.replace(plain, ranked=ranked))
    assert first.ranked_json == ranked
    second = runs.record(screen_id, ev("b2", {"aaa": 0.20}))
    assert second.ranked_json is None
    assert [r.ranked_json for r in runs.all(screen_id)] == [None, ranked]
