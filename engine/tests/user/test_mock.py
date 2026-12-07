"""WT-51: the saved-screens mock is the engine's own runs and diffs, and regenerates the same."""

from pathlib import Path
from typing import Any

import duckdb
import pytest

from glint.contracts.api import (
    SavedScreenListResponse,
    ScreenRunDiffResponse,
    ScreenRunListResponse,
    WatchlistListResponse,
)
from glint.contracts.metrics import load_registry
from glint.core.paths import Paths
from glint.fixtures import synthetic
from glint.research.mock import CREATED
from glint.user import mock
from glint.user.runs import evaluate

N = 400
Made = tuple[dict[str, Any], list[str], Path]


@pytest.fixture(scope="module")
def made(tmp_path_factory: pytest.TempPathFactory) -> Made:
    tmp = tmp_path_factory.mktemp("saved-mock")
    db_path, build = synthetic.run(N, 7, Paths(raw_dir=tmp / "raw", db_dir=tmp / "data"), None)
    tickers = [c.ticker for c in build.companies[:300]]
    registry = load_registry(treat_all_as_live=True)
    body = mock.responses(db_path, synthetic.BUILD_ID, CREATED, tickers, registry)
    assert mock.responses(db_path, synthetic.BUILD_ID, CREATED, tickers, registry) == body
    return body, tickers, db_path


def test_every_screen_has_a_run_per_build_newest_first(made: Made) -> None:
    body, _, _ = made
    screens = SavedScreenListResponse.model_validate(body["screens"]).screens
    assert [s.name for s in screens] == [mock.preset(p)[0] for p in mock.PRESETS]
    for s in screens:
        runs = ScreenRunListResponse.model_validate(body["runs"][s.id]).runs
        assert [r.build_id for r in runs] == [
            "synthetic", "synthetic-1w", "synthetic-2w", "synthetic-3w"
        ]  # fmt: skip
        assert s.last_run == runs[0]
        assert [r.run_at for r in runs] == sorted((r.run_at for r in runs), reverse=True)
        assert all(r.total == len(r.tickers) for r in runs)


def test_the_latest_diff_is_the_engines_and_names_the_filter(made: Made) -> None:
    body, tickers, _ = made
    moved = 0
    for sid, raw in body["diffs"].items():
        diff = ScreenRunDiffResponse.model_validate(raw).diff
        runs = ScreenRunListResponse.model_validate(body["runs"][sid]).runs
        assert diff.screen_id == sid and diff.previous_build_id == "synthetic-1w"
        now, before = set(runs[0].tickers), set(runs[1].tickers)
        assert {e.ticker for e in diff.entered} == now - before
        assert {e.ticker for e in diff.left} == before - now
        for e in [*diff.entered, *diff.left]:
            assert e.ticker in tickers, "moved companies are ones the web mocks ship"
            assert e.changes and e.changes[0].metric
        moved += len(diff.entered) + len(diff.left)
    assert moved > 0


def test_the_build_itself_is_left_as_it_was(made: Made) -> None:
    body, _, db_path = made
    registry = load_registry(treat_all_as_live=True)

    with duckdb.connect(str(db_path), read_only=True) as con:
        for n, p in enumerate(mock.PRESETS, 1):
            truth = evaluate(con, mock.preset(p)[1], registry, synthetic.BUILD_ID)
            latest = ScreenRunListResponse.model_validate(body["runs"][f"mock-screen-{n}"]).runs[0]
            assert latest.tickers == truth.tickers


def test_watchlists_hold_shipped_tickers(made: Made) -> None:
    body, tickers, _ = made
    lists = WatchlistListResponse.model_validate(body["watchlists"]).watchlists
    assert [w.name for w in lists] == [name for name, _, _ in mock.WATCHLISTS]
    assert all(i.ticker in tickers for w in lists for i in w.items)
