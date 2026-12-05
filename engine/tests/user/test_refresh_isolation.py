"""Principle 9: a refresh never touches the user database (written first, WT-12 step 1).

A populated `user.sqlite` (saved screen, run, watchlist, layout, owner settings) goes through
every kind of rebuild: the real stages cold, partial (`--from metrics`) and offline, a failing
run, pruning, and the synthetic build. Afterwards every `user.sqlite*` file is
byte-identical with the same mtime, and nothing in the run tried to open one: not through
sqlite3, not through DuckDB, not through Python's `open`.
"""

import builtins
import io
import os
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from datetime import date, datetime
from pathlib import Path

import duckdb
import pytest

from glint.contracts.pipeline import BuildOptions
from glint.core.paths import Paths
from glint.core.settings import Settings
from glint.fixtures import synthetic as synthetic_fixtures
from glint.ingest.prices import backfill
from glint.ingest.prices.provider import latest_requestable
from glint.pipeline.runner import Runner
from glint.user.db import UserDatabase, new_id, now_utc
from tests.pipeline.helpers import fake_pipeline, ticking_clock
from tests.pipeline.test_e2e import PINNED_NOW, fake_sec, stages
from tests.prices.helpers import FakeProvider

Fingerprint = dict[str, tuple[bytes, int]]


@pytest.fixture(autouse=True)
def pinned_price_clock(monkeypatch: pytest.MonkeyPatch) -> None:
    """As in tests/pipeline/test_e2e.py: the price stage fetches the same days whatever today is."""

    def pinned(_now: datetime | None = None) -> date:
        return latest_requestable(PINNED_NOW)

    monkeypatch.setattr(backfill, "latest_requestable", pinned)


def seed_user_db(paths: Paths) -> None:
    """One of everything WT-12 stores, written the way the API writes it, then closed."""
    db = UserDatabase(paths.user_db)
    owner = db.ensure()
    now = now_utc()
    screen_id, watchlist_id = new_id(), new_id()
    with closing(db.connect()) as con:
        con.execute(
            "INSERT INTO saved_screens VALUES (?, ?, 'Mine', '{\"filters\": null}', ?, ?)",
            (screen_id, owner.id, now, now),
        )
        con.execute(
            "INSERT INTO screen_runs (id, owner_id, screen_id, build_id, tickers_json,"
            " counts_json, run_at, screen_hash, detail_json, diff_json) VALUES"
            " (?, ?, ?, 'b1', '[\"AAPL\"]', '{\"total\": 1}', ?, 'h', '{\"rows\": {}}', '{}')",
            (new_id(), owner.id, screen_id, now),
        )
        con.execute(
            "INSERT INTO watchlists VALUES (?, ?, 'Watch', ?)", (watchlist_id, owner.id, now)
        )
        con.execute(
            "INSERT INTO watchlist_items VALUES (?, ?, 'AAPL', 'a note', ?)",
            (owner.id, watchlist_id, now),
        )
        con.execute(
            "INSERT INTO layouts VALUES (?, ?, 'dashboard', '{\"panels\": []}', ?)",
            (new_id(), owner.id, now),
        )
        con.execute(
            'UPDATE owners SET settings_json = \'{"theme": "assay"}\' WHERE id = ?', (owner.id,)
        )
        con.execute("PRAGMA wal_checkpoint(TRUNCATE)")


def fingerprint(paths: Paths) -> Fingerprint:
    files = sorted(paths.db_dir.glob(paths.user_db.name + "*"))
    assert paths.user_db in files
    return {p.name: (p.read_bytes(), p.stat().st_mtime_ns) for p in files}


def is_user_file(target: object, user_db: Path) -> bool:
    if isinstance(target, int):  # a file descriptor, not a path
        return False
    try:
        name = os.fsdecode(target)  # type: ignore[arg-type]
    except TypeError:
        return False
    if name in {"", ":memory:"}:
        return False
    return Path(name).resolve().name.startswith(user_db.name) and (
        Path(name).resolve().parent == user_db.parent.resolve()
    )


@pytest.fixture
def opened_user_files(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> Iterator[list[str]]:
    """Every attempt to open a `user.sqlite*` file, by any of the routes Python code could take."""
    user_db = Paths.from_settings(settings).user_db
    seen: list[str] = []

    def spying(label: str, real: object, arg: int = 0) -> object:
        def spy(*args: object, **kwargs: object) -> object:
            target = args[arg] if len(args) > arg else next(iter(kwargs.values()), None)
            if is_user_file(target, user_db):
                seen.append(f"{label}({target})")
            return real(*args, **kwargs)  # type: ignore[operator]

        return spy

    monkeypatch.setattr(sqlite3, "connect", spying("sqlite3.connect", sqlite3.connect))
    monkeypatch.setattr(duckdb, "connect", spying("duckdb.connect", duckdb.connect))
    monkeypatch.setattr(builtins, "open", spying("open", builtins.open))
    monkeypatch.setattr(io, "open", spying("io.open", io.open))
    monkeypatch.setattr(os, "open", spying("os.open", os.open))
    yield seen


def test_real_refreshes_leave_user_sqlite_untouched(
    settings: Settings, opened_user_files: list[str]
) -> None:
    paths = Paths.from_settings(settings)
    seed_user_db(paths)
    before = fingerprint(paths)
    opened_user_files.clear()  # seeding opened it on purpose; the refreshes must not

    transport, _ = fake_sec()
    clock = ticking_clock()
    runner = Runner(settings, stages(transport, FakeProvider()), clock=clock)
    cold = runner.run()
    assert cold.published, cold.error
    partial = runner.run(from_="metrics")
    assert partial.published, partial.error
    failed = Runner(settings, fake_pipeline(metrics={"fail": True}), clock=clock).run()
    assert not failed.published
    offline = runner.run(BuildOptions(no_download=True))  # publishes and prunes
    assert offline.published, offline.error

    assert opened_user_files == []
    assert fingerprint(paths) == before
    assert len(list(paths.builds_dir.glob("*.duckdb"))) == 2, "pruning ran"


def test_synthetic_build_leaves_user_sqlite_untouched(
    settings: Settings, opened_user_files: list[str]
) -> None:
    paths = Paths.from_settings(settings)
    seed_user_db(paths)
    before = fingerprint(paths)
    opened_user_files.clear()

    synthetic_fixtures.run(200, 7, paths, mocks_dir=None)

    assert paths.current_pointer.exists()
    assert opened_user_files == []
    assert fingerprint(paths) == before


def test_the_spy_would_catch_an_open(settings: Settings, opened_user_files: list[str]) -> None:
    """Guard on the guard: each route the spy watches does report the user database."""
    paths = Paths.from_settings(settings)
    seed_user_db(paths)
    opened_user_files.clear()
    sqlite3.connect(paths.user_db).close()
    with open(paths.user_db, "rb"):  # noqa: PTH123 (the builtin is what the spy watches)
        pass
    os.close(os.open(paths.user_db, os.O_RDONLY))
    assert [s.split("(")[0] for s in opened_user_files] == ["sqlite3.connect", "open", "os.open"]
