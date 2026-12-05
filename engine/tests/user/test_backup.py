"""`glint user backup`: a dated copy that opens, passes integrity_check and holds the data."""

import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

import pytest
from typer.testing import CliRunner

from glint.cli import app
from glint.user.backup import backup
from glint.user.db import UserDatabase, UserDbError
from glint.user.repos import SavedScreens, Watchlists

NOW = datetime(2026, 12, 4, 9, 15, 3, tzinfo=UTC)


def seeded(path: Path) -> UserDatabase:
    db = UserDatabase(path)
    owner = db.ensure()
    with closing(db.connect()) as con:
        SavedScreens(con, owner.id).create("Mine", {"filters": None})
        wl = Watchlists(con, owner.id).create("Watch")
        Watchlists(con, owner.id).add(wl.id, "AAPL", "note")
    return db


def test_backup_is_dated_complete_and_verified(tmp_path: Path) -> None:
    db = seeded(tmp_path / "data" / "user.sqlite")
    # Keep a connection open with an uncheckpointed write, as the API would: the committed
    # row lives only in the -wal file, which a plain `cp` of user.sqlite would miss.
    with closing(db.connect()) as live:
        live.execute("PRAGMA wal_autocheckpoint = 0")
        owner = db.ensure()
        SavedScreens(live, owner.id).create("Only in the WAL", {"filters": None})
        assert (tmp_path / "data" / "user.sqlite-wal").stat().st_size > 0

        result = backup(db.path, tmp_path / "backups", NOW)

    assert result.path == tmp_path / "backups" / "user-2026-12-04T091503Z.sqlite"
    assert result.integrity == "ok" and result.schema_version >= 1
    assert sorted(p.name for p in (tmp_path / "backups").iterdir()) == [result.path.name]
    with closing(sqlite3.connect(result.path)) as copy:
        assert copy.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert copy.execute("PRAGMA journal_mode").fetchone()[0] == "delete"
        names = [r[0] for r in copy.execute("SELECT name FROM saved_screens ORDER BY name")]
        assert names == ["Mine", "Only in the WAL"]
        assert copy.execute("SELECT ticker, note FROM watchlist_items").fetchall() == [
            ("AAPL", "note")
        ]


def test_two_backups_in_one_second_keep_both(tmp_path: Path) -> None:
    db = seeded(tmp_path / "user.sqlite")
    first = backup(db.path, tmp_path / "b", NOW)
    second = backup(db.path, tmp_path / "b", NOW)
    assert first.path != second.path and second.path.name == "user-2026-12-04T091503Z-2.sqlite"


def test_no_database_no_backup(tmp_path: Path) -> None:
    with pytest.raises(UserDbError, match="nothing to back up"):
        backup(tmp_path / "missing.sqlite", tmp_path / "b")
    assert not (tmp_path / "missing.sqlite").exists()


def test_backup_never_migrates_or_changes_the_source(tmp_path: Path) -> None:
    db = seeded(tmp_path / "user.sqlite")
    with closing(db.connect()) as con:
        con.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    before = db.path.read_bytes()
    backup(db.path, tmp_path / "b", NOW)
    assert db.path.read_bytes() == before


def test_cli_writes_into_glintdata_backups(db_dir: Path) -> None:
    seeded(db_dir / "user.sqlite")
    result = CliRunner().invoke(app, ["user", "backup"])
    assert result.exit_code == 0, result.output
    (copy,) = (db_dir.parent / "backups").iterdir()  # raw dir is <tmp>/raw → <tmp>/backups
    assert copy.name.startswith("user-") and copy.suffix == ".sqlite"
    assert "integrity_check: ok" in result.output


def test_backup_while_another_writer_holds_the_lock(tmp_path: Path) -> None:
    """The fund run may be mid-write: the backup copies the last committed state, without
    the uncommitted row and without waiting for or breaking the writer."""
    db = seeded(tmp_path / "user.sqlite")
    owner = db.ensure()
    with closing(db.connect()) as writer:
        writer.execute("BEGIN IMMEDIATE")
        writer.execute(
            "INSERT INTO saved_screens (id, owner_id, name, screen_json, created_at, updated_at)"
            " VALUES ('pending', ?, 'Uncommitted', '{}', 'now', 'now')",
            (owner.id,),
        )
        result = backup(db.path, tmp_path / "b", NOW)
        writer.execute("COMMIT")
    with closing(sqlite3.connect(result.path)) as copy:
        assert [r[0] for r in copy.execute("SELECT name FROM saved_screens")] == ["Mine"]
    assert result.integrity == "ok"


def test_cli_without_a_database_fails_cleanly(db_dir: Path) -> None:
    result = CliRunner().invoke(app, ["user", "backup"])
    assert result.exit_code == 1
    assert "nothing to back up" in result.output
