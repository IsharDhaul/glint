"""`glint user backup`: a dated, self-contained copy of user.sqlite (WT-12 step 8).

user.sqlite runs in WAL mode, so a plain file copy can miss committed pages still in the
`-wal` file or catch a half-written page. SQLite's online backup API copies a consistent
snapshot even while the API or the fund run is writing. The copy is switched to a rollback
journal (one file, no `-wal`/`-shm`), checked with `PRAGMA integrity_check`, and only then
renamed into place, so a backup file that exists is a backup that passed.

The source is opened read-only and never migrated: a backup is exactly what was there, which
is what you want before a migration. Backups are never deleted automatically.
"""

import sqlite3
from contextlib import closing
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from glint.core.settings import Settings
from glint.user.db import UserDbError

BACKUP_PREFIX = "user-"


@dataclass(frozen=True)
class BackupResult:
    path: Path
    bytes: int
    schema_version: int
    integrity: str


def backups_dir(settings: Settings) -> Path:
    """`~/GlintData/backups/` by default: next to `raw/`, outside the repo and `data/`."""
    return settings.raw_dir.parent / "backups"


def _target(dest_dir: Path, now: datetime) -> Path:
    stem = f"{BACKUP_PREFIX}{now.astimezone(UTC):%Y-%m-%dT%H%M%SZ}"
    path = dest_dir / f"{stem}.sqlite"
    n = 2
    while path.exists():  # two backups in one second keep both
        path = dest_dir / f"{stem}-{n}.sqlite"
        n += 1
    return path


def backup(user_db: Path, dest_dir: Path, now: datetime | None = None) -> BackupResult:
    """Copy `user_db` into `dest_dir` as `user-<UTC timestamp>.sqlite` and verify it."""
    if not user_db.is_file():
        raise UserDbError(f"no user database at {user_db}: nothing to back up")
    dest_dir.mkdir(parents=True, exist_ok=True)
    target = _target(dest_dir, now or datetime.now(UTC))
    partial = target.with_name(target.name + ".partial")
    try:
        with (
            closing(sqlite3.connect(f"{user_db.resolve().as_uri()}?mode=ro", uri=True)) as src,
            closing(sqlite3.connect(partial)) as dst,
        ):
            src.backup(dst)
            dst.execute("PRAGMA journal_mode = DELETE")
        with closing(sqlite3.connect(f"{partial.resolve().as_uri()}?mode=ro", uri=True)) as chk:
            integrity = str(chk.execute("PRAGMA integrity_check").fetchone()[0])
            version_row = chk.execute("SELECT MAX(version) FROM schema_migrations").fetchone()
        if integrity != "ok":
            raise UserDbError(f"backup failed PRAGMA integrity_check: {integrity}")
        partial.replace(target)
    finally:
        partial.unlink(missing_ok=True)
    return BackupResult(
        path=target,
        bytes=target.stat().st_size,
        schema_version=int(version_row[0] or 0),
        integrity=integrity,
    )
