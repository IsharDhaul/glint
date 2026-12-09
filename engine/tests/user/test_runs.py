"""Run history and the entered/left diff on two synthetic builds whose differences we plant.

Build A is the synthetic build. Build B is a copy with planted changes, so every value the diff
reports is one this test wrote: no number is taken on trust from the code under test.
"""

import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any

import duckdb
import pytest

from glint.contracts.screen import Screen
from glint.core.paths import Paths
from glint.fixtures import synthetic as synthetic_fixtures
from glint.screen.engine import registry_for_build, run_screen
from glint.user.runs import Evaluation, diff, evaluate, membership_hash

SCREEN = Screen.model_validate(
    {
        "filters": {
            "op": "and",
            "children": [
                {"metric": "roic", "cmp": "gte", "value": 0.15},
                {"metric": "fcf_yield", "cmp": "gte", "value": 0.05},
            ],
        }
    }
)
ROIC_LABEL_PATH = ["filters", "children", 0]
FCF_PATH = ["filters", "children", 1]


@pytest.fixture(scope="module")
def build_a(tmp_path_factory: pytest.TempPathFactory) -> Path:
    d = tmp_path_factory.mktemp("synthetic")
    db, _ = synthetic_fixtures.run(400, 7, Paths(raw_dir=d / "raw", db_dir=d / "data"), None)
    return db


def run(db: Path, build_id: str, screen: Screen = SCREEN) -> Evaluation:
    with duckdb.connect(str(db), read_only=True) as con:
        return evaluate(con, screen, registry_for_build(con), build_id)


def plant(build_a: Path, tmp_path: Path, edit: Callable[[duckdb.DuckDBPyConnection], None]) -> Path:
    db = tmp_path / "b.duckdb"
    shutil.copy(build_a, db)
    with duckdb.connect(str(db)) as con:
        edit(con)
    return db


def pick(db: Path, ev: Evaluation, where: str) -> tuple[str, str]:
    """(cik, ticker) of the first company in `ev`'s universe matching `where`."""
    with duckdb.connect(str(db), read_only=True) as con:
        row = con.execute(
            f"SELECT cik, ticker FROM metrics_snapshot WHERE list_contains($ciks, cik) AND {where}"
            " ORDER BY ticker LIMIT 1",
            {"ciks": list(ev.detail["rows"])},
        ).fetchone()
    assert row is not None, where
    return row[0], row[1]


def test_evaluation_matches_the_screen_engine(build_a: Path) -> None:
    ev = run(build_a, "a")
    with duckdb.connect(str(build_a), read_only=True) as con:
        response = run_screen(
            con, SCREEN.model_copy(update={"limit": 1000}), registry_for_build(con)
        )
        engine = response.response
    assert ev.tickers == sorted(r.ticker for r in engine.results)
    assert len(ev.tickers) == engine.total
    assert ev.universe_count == engine.universe_count
    assert ev.screen_hash == membership_hash(SCREEN)


RANKED = Screen.model_validate(
    {
        **SCREEN.model_dump(mode="json"),
        "rank": {
            "method": "percentile_composite",
            "factors": [{"metric": "roic", "weight": 0.5}, {"metric": "fcf_yield", "weight": 0.5}],
        },
        "limit": 1000,
    }
)


def test_a_run_keeps_the_screen_engines_rank_order(build_a: Path) -> None:
    """USER_SCHEMA_VERSION 3: the stored order is the results' order, position and score."""
    ev = run(build_a, "a", RANKED)
    with duckdb.connect(str(build_a), read_only=True) as con:
        results = run_screen(con, RANKED, registry_for_build(con)).response.results
    assert ev.ranked is not None and ev.ranked["ranked"] is True
    rows = ev.ranked["rows"]
    ranked_results = [r for r in results if r.rank is not None]
    assert len(rows) >= 2
    assert [(x["cik"], x["ticker"], x["rank"], x["score"]) for x in rows] == [
        (r.cik, r.ticker, r.rank, r.rank_score) for r in ranked_results
    ]
    assert [x["rank"] for x in rows] == list(range(1, len(rows) + 1))
    assert {x["ticker"] for x in rows} <= set(ev.tickers)


def test_a_screen_without_a_rank_block_stores_no_ranks(build_a: Path) -> None:
    ev = run(build_a, "a")
    assert ev.ranked == {"v": 1, "ranked": False, "rows": []}


def test_deciding_conditions_match_the_engines_near_misses(build_a: Path) -> None:
    """runs.py copies the near-miss helpers (they're private to the screen package): for every
    near miss the engine reports, the run picked the same condition, value and threshold."""
    screen = Screen.model_validate(
        {
            "filters": {
                "op": "and",
                "children": [
                    {"metric": "roic", "cmp": "gte", "value": 0.15},
                    {
                        "op": "or",
                        "children": [
                            {"metric": "fcf_yield", "cmp": "gte", "value": 0.05},
                            {
                                "metric": "operating_margin",
                                "cmp": "pct_rank_gte",
                                "value": 0.8,
                                "within": "sector",
                            },
                        ],
                    },
                    {"metric": "gross_margin", "cmp": "vs_sector_median_gte", "value": 0.0},
                ],
            }
        }
    )
    ev = run(build_a, "a", screen)
    with duckdb.connect(str(build_a), read_only=True) as con:
        near = run_screen(con, screen, registry_for_build(con)).response.near_misses
    assert near, "the synthetic build has near misses for this screen"
    leaves = ev.detail["leaves"]
    for nm in near:
        item = ev.detail["rows"][nm.cik]
        [(step, leaf)] = item["f"].items()
        assert ["filters", "children", int(step) - 1] == nm.failed_filter_path
        assert leaves[str(leaf)]["metric"] == nm.metric
        entry = item["x"][str(leaf)]
        assert entry[0] is False and entry[1] == nm.value
        rest = list(entry[2:])
        threshold = (
            leaves[str(leaf)]["threshold"] if "threshold" in leaves[str(leaf)] else rest.pop(0)
        )
        assert threshold == nm.threshold
        note = ev.detail["notes"][rest.pop(0)] if rest else None
        expected = nm.note.model_dump(mode="json") if nm.note is not None else None
        assert note == expected, nm.ticker


def test_first_run_has_nothing_to_compare(build_a: Path) -> None:
    d = diff("s1", run(build_a, "a"), None)
    assert d == {"screen_id": "s1", "build_id": "a", "previous_build_id": None,
                 "comparable": True, "entered": [], "left": []}  # fmt: skip


def test_entered_and_left_name_the_filter_with_both_values(build_a: Path, tmp_path: Path) -> None:
    before = run(build_a, "a")
    passing = set(before.tickers)
    leaver_cik, leaver = pick(build_a, before, "roic >= 0.2 AND fcf_yield >= 0.06")
    enterer_cik, enterer = pick(
        build_a, before, "roic < 0.1 AND roic IS NOT NULL AND fcf_yield >= 0.06"
    )
    assert leaver in passing and enterer not in passing
    with duckdb.connect(str(build_a), read_only=True) as con:
        (leaver_roic,) = con.execute(
            "SELECT roic FROM metrics_snapshot WHERE cik = ?", [leaver_cik]
        ).fetchone() or (None,)
        (enterer_roic,) = con.execute(
            "SELECT roic FROM metrics_snapshot WHERE cik = ?", [enterer_cik]
        ).fetchone() or (None,)

    def edit(con: duckdb.DuckDBPyConnection) -> None:
        con.execute("UPDATE metrics_snapshot SET roic = 0.12 WHERE cik = ?", [leaver_cik])
        con.execute("UPDATE metrics_snapshot SET roic = 0.31 WHERE cik = ?", [enterer_cik])

    after = run(plant(build_a, tmp_path, edit), "b")
    d = diff("s1", after, before)
    assert d["previous_build_id"] == "a" and d["comparable"] is True
    assert [e["ticker"] for e in d["entered"]] == [enterer]
    assert [e["ticker"] for e in d["left"]] == [leaver]

    [entered] = d["entered"]
    assert entered["cause"] == "filters" and entered["cik"] == enterer_cik
    [change] = entered["changes"]
    assert change["filter_path"] == ROIC_LABEL_PATH and change["metric"] == "roic"
    assert change["cmp"] == "gte" and "ROIC" in change["label"]
    assert change["before"] == {"passed": False, "value": pytest.approx(enterer_roic),
                                "threshold": 0.15, "note": None}  # fmt: skip
    assert change["after"] == {"passed": True, "value": 0.31, "threshold": 0.15, "note": None}

    [left] = d["left"]
    assert left["cause"] == "filters" and left["cik"] == leaver_cik
    [change] = left["changes"]
    assert change["filter_path"] == ROIC_LABEL_PATH
    assert change["before"]["passed"] is True
    assert change["before"]["value"] == pytest.approx(leaver_roic)
    assert change["after"] == {"passed": False, "value": 0.12, "threshold": 0.15, "note": None}


def test_a_null_value_carries_the_builds_reason(build_a: Path, tmp_path: Path) -> None:
    before = run(build_a, "a")
    cik, ticker = pick(build_a, before, "roic >= 0.2 AND fcf_yield >= 0.06")

    def edit(con: duckdb.DuckDBPyConnection) -> None:
        con.execute("UPDATE metrics_snapshot SET fcf_yield = NULL WHERE cik = ?", [cik])
        con.execute("DELETE FROM metric_notes WHERE cik = ? AND metric_id = 'fcf_yield'", [cik])
        con.execute(
            "INSERT INTO metric_notes VALUES (?, 'fcf_yield', 'NEGATIVE_DENOMINATOR', 'planted')",
            [cik],
        )

    d = diff("s1", run(plant(build_a, tmp_path, edit), "b"), before)
    [left] = d["left"]
    assert left["ticker"] == ticker
    [change] = left["changes"]
    assert change["filter_path"] == FCF_PATH
    assert change["after"] == {
        "passed": False, "value": None, "threshold": 0.05,
        "note": {"code": "NEGATIVE_DENOMINATOR", "message": "planted"},
    }  # fmt: skip


def test_universe_moves_and_ticker_changes(build_a: Path, tmp_path: Path) -> None:
    before = run(build_a, "a")
    passing_ciks = [cik for cik, item in before.detail["rows"].items() if "f" not in item]
    stale_cik, renamed_cik = passing_ciks[0], passing_ciks[1]

    def edit(con: duckdb.DuckDBPyConnection) -> None:
        con.execute("UPDATE metrics_snapshot SET is_stale = TRUE WHERE cik = ?", [stale_cik])
        con.execute("UPDATE metrics_snapshot SET ticker = 'ZZRN' WHERE cik = ?", [renamed_cik])

    after = run(plant(build_a, tmp_path, edit), "b")
    d = diff("s1", after, before)
    assert d["entered"] == []
    [left] = d["left"]
    assert left["cik"] == stale_cik and left["cause"] == "universe" and left["changes"] == []
    assert left["note"] == "Not in this build's universe."
    assert left["name"] == before.detail["rows"][stale_cik]["n"]
    assert "ZZRN" in after.tickers  # the renamed company is still in, under its new ticker

    # And back: it rejoins the universe.
    back = diff("s1", run(build_a, "c"), after)
    [entered] = back["entered"]
    assert entered["cik"] == stale_cik and entered["cause"] == "universe"


def test_diff_entries_carry_the_display_name(build_a: Path, tmp_path: Path) -> None:
    """contract 2026-12-05: each entry has the run's display_name beside the SEC name; a run
    stored before display names were kept has none, so the entry says null (never a guess)."""
    before = run(build_a, "a")
    leaver_cik, _ = pick(build_a, before, "roic >= 0.2 AND fcf_yield >= 0.06")
    enterer_cik, _ = pick(build_a, before, "roic < 0.1 AND roic IS NOT NULL AND fcf_yield >= 0.06")

    def edit(con: duckdb.DuckDBPyConnection) -> None:
        con.execute("UPDATE metrics_snapshot SET roic = 0.12 WHERE cik = ?", [leaver_cik])
        con.execute("UPDATE metrics_snapshot SET roic = 0.31 WHERE cik = ?", [enterer_cik])
        con.execute(
            "UPDATE metrics_snapshot SET display_name = 'Planted Display' WHERE cik = ?",
            [enterer_cik],
        )

    db_b = plant(build_a, tmp_path, edit)
    after = run(db_b, "b")
    with duckdb.connect(str(db_b), read_only=True) as con:
        names = dict(con.execute("SELECT cik, name FROM metrics_snapshot").fetchall())
        shown = dict(con.execute("SELECT cik, display_name FROM metrics_snapshot").fetchall())
    d = diff("s1", after, before)
    [entered], [left] = d["entered"], d["left"]
    assert (entered["name"], entered["display_name"]) == (names[enterer_cik], "Planted Display")
    assert (left["name"], left["display_name"]) == (names[leaver_cik], shown[leaver_cik])
    assert left["display_name"] is not None

    # A previous run stored before the display name was kept ("d" absent from its detail).
    for item in before.detail["rows"].values():
        item.pop("d", None)
    [left] = diff("s1", after, before)["left"]
    assert (left["name"], left["display_name"]) == (names[leaver_cik], None)


def test_editing_the_filters_makes_runs_incomparable(build_a: Path) -> None:
    before = run(build_a, "a")
    edited: dict[str, Any] = SCREEN.model_dump(mode="json")
    edited["filters"]["children"][0]["value"] = 0.25
    after = run(build_a, "b", Screen.model_validate(edited))
    d = diff("s1", after, before)
    assert d["comparable"] is False
    assert d["left"] and all(e["cause"] == "screen_edited" for e in d["left"])
    assert {e["ticker"] for e in d["left"]} == set(before.tickers) - set(after.tickers)


def test_columns_sort_and_limit_dont_change_membership() -> None:
    other = SCREEN.model_copy(update={"limit": 5, "name": "x", "columns": ["ticker", "roic"]})
    assert membership_hash(other) == membership_hash(SCREEN)


def test_a_group_filter_reports_its_deciding_condition(build_a: Path, tmp_path: Path) -> None:
    """OR fails only when every child fails; the diff reports the closest one."""
    screen = Screen.model_validate(
        {
            "filters": {
                "op": "and",
                "children": [
                    {
                        "op": "or",
                        "children": [
                            {"metric": "roic", "cmp": "gte", "value": 0.15},
                            {"metric": "fcf_yield", "cmp": "gte", "value": 0.05},
                        ],
                    }
                ],
            }
        }
    )
    before = run(build_a, "a", screen)
    cik, ticker = pick(
        build_a, before, "roic >= 0.2 AND fcf_yield < 0.05 AND fcf_yield IS NOT NULL"
    )
    assert ticker in before.tickers

    def edit(con: duckdb.DuckDBPyConnection) -> None:
        # roic 0.14 is 6.7% short of 0.15; fcf_yield stays further below 0.05 (or is planted so)
        con.execute(
            "UPDATE metrics_snapshot SET roic = 0.14, fcf_yield = -0.5 WHERE cik = ?", [cik]
        )

    d = diff("s1", run(plant(build_a, tmp_path, edit), "b", screen), before)
    [left] = d["left"]
    [change] = left["changes"]
    assert change["filter_path"] == ["filters", "children", 0]
    assert change["metric"] == "roic"
    assert change["before"]["passed"] is True and change["after"]["value"] == 0.14


def test_previous_run_without_detail_still_gives_exact_sets(build_a: Path) -> None:
    current = run(build_a, "b")
    previous_tickers = [*current.tickers[1:], "GONE"]
    d = diff("s1", current, None, previous_run=("old", "", previous_tickers))
    assert [e["ticker"] for e in d["entered"]] == [current.tickers[0]]
    assert [e["ticker"] for e in d["left"]] == ["GONE"]
    assert all(e["cause"] == "not_recorded" for e in d["entered"] + d["left"])


def test_vs_median_filters_keep_each_rows_own_threshold(build_a: Path, tmp_path: Path) -> None:
    """A vs-median threshold differs by sector and by build, so it's stored per row."""
    screen = Screen.model_validate(
        {
            "filters": {
                "op": "and",
                "children": [{"metric": "roic", "cmp": "vs_sector_median_gte", "value": 0.05}],
            }
        }
    )
    before = run(build_a, "a", screen)
    cik = next(c for c, item in before.detail["rows"].items() if "f" not in item)

    def edit(con: duckdb.DuckDBPyConnection) -> None:
        con.execute("UPDATE metrics_snapshot SET roic = -0.9 WHERE cik = ?", [cik])

    d = diff("s1", run(plant(build_a, tmp_path, edit), "b", screen), before)
    [left] = [e for e in d["left"] if e["cik"] == cik]
    [change] = left["changes"]
    b, a = change["before"], change["after"]
    assert b["passed"] is True and a["passed"] is False and a["value"] == -0.9
    assert isinstance(b["threshold"], float) and isinstance(a["threshold"], float)
    assert b["value"] >= b["threshold"] and a["value"] < a["threshold"]


def test_a_null_vs_median_threshold_carries_a_reason(build_a: Path, tmp_path: Path) -> None:
    """Review fix: with too few peers the median (so the threshold) is null while the raw value
    is present. The entry must still say why, as the engine's near misses do."""
    screen = Screen.model_validate(
        {
            "filters": {
                "op": "and",
                "children": [{"metric": "roic", "cmp": "vs_sector_median_gte", "value": 0.0}],
            }
        }
    )
    before = run(build_a, "a", screen)
    cik = next(c for c, item in before.detail["rows"].items() if "f" not in item)
    with duckdb.connect(str(build_a), read_only=True) as con:
        (sector,) = con.execute(
            "SELECT sector FROM metrics_snapshot WHERE cik = ?", [cik]
        ).fetchone() or ("",)

    def edit(con: duckdb.DuckDBPyConnection) -> None:
        # Leave only this company with a roic in its sector: fewer than small_peer_group_min.
        con.execute(
            "UPDATE metrics_snapshot SET roic = NULL WHERE sector = ? AND cik <> ?", [sector, cik]
        )

    d = diff("s1", run(plant(build_a, tmp_path, edit), "b", screen), before)
    [left] = [e for e in d["left"] if e["cik"] == cik]
    after = left["changes"][0]["after"]
    assert after["passed"] is False and after["value"] is not None and after["threshold"] is None
    assert after["note"]["code"] == "SMALL_PEER_GROUP"


def test_an_edit_with_a_ticker_change_is_matched_by_cik(build_a: Path, tmp_path: Path) -> None:
    before = run(build_a, "a")
    cik = next(c for c, item in before.detail["rows"].items() if "f" not in item)

    def edit(con: duckdb.DuckDBPyConnection) -> None:
        con.execute("UPDATE metrics_snapshot SET ticker = 'ZZNEW' WHERE cik = ?", [cik])

    edited: dict[str, Any] = SCREEN.model_dump(mode="json")
    edited["filters"]["children"][1]["value"] = 0.049  # a filter edit: not comparable
    after = run(plant(build_a, tmp_path, edit), "b", Screen.model_validate(edited))
    d = diff("s1", after, before)
    assert d["comparable"] is False
    moved = {e["cik"] for e in d["entered"] + d["left"]}
    assert cik not in moved, "the renamed company passed both runs: neither entered nor left"


def test_no_detail_previous_run_never_invents_a_cik_and_checks_the_hash(build_a: Path) -> None:
    current = run(build_a, "b")
    d = diff("s1", current, None, previous_run=("old", "", [*current.tickers, "GONE"]))
    [gone] = d["left"]
    assert (gone["cik"], gone["ticker"], gone["name"]) == ("", "GONE", "")
    assert "recorded no CIK or name" in gone["note"]
    edited = diff("s1", current, None, previous_run=("old", "other-hash", current.tickers[1:]))
    assert edited["comparable"] is False
    assert [e["cause"] for e in edited["entered"]] == ["screen_edited"]
