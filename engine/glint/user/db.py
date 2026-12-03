"""Open `user.sqlite`: WAL mode, foreign keys, numbered forward-only migrations, the local owner.

`db.py` and `migrations/` belong to WT-18 (the contract); repositories, backup and the API that
uses them belong to WT-12 and later worktrees. A refresh never imports this module.

- Migrations are `migrations/NNNN_<name>.sql`, applied in order, each in its own transaction,
  and recorded in `schema_migrations`. Applied files are never edited; a change is a new file.
- A database newer than this code's `USER_SCHEMA_VERSION` is refused, never downgraded.
- The first open creates the one local owner (D4). There is no login until Glint is shared.
- Each migration runs inside `BEGIN IMMEDIATE`, where `PRAGMA foreign_keys` has no effect: a
  migration that rebuilds a table must not rely on switching foreign keys off.
"""

import re
import sqlite3
import threading
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import orjson

from glint.contracts.user import LOCAL_OWNER_NAME, USER_SCHEMA_VERSION, OwnerRow
from glint.core.errors import GlintError

MIGRATIONS_DIR = Path(__file__).parent / "migrations"
MIGRATION_RE = re.compile(r"^(\d{4})_([a-z0-9_]+)\.sql$")
BUSY_TIMEOUT_MS = 5_000  # the API and the scheduled fund run both write (D16)

SCHEMA_MIGRATIONS_DDL = """
CREATE TABLE IF NOT EXISTS schema_migrations (
    version INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    applied_at TEXT NOT NULL
)"""


class UserDbError(GlintError):
    code = "USER_DB"


@dataclass(frozen=True)
class Migration:
    version: int
    name: str
    path: Path


def now_utc() -> str:
    return datetime.now(UTC).isoformat(timespec="microseconds")


def new_id() -> str:
    return uuid.uuid4().hex


def migrations(folder: Path = MIGRATIONS_DIR) -> list[Migration]:
    """Every migration file, in order. Versions must run 1, 2, 3… with no gaps."""
    found: list[Migration] = []
    for path in sorted(folder.glob("*.sql")):
        m = MIGRATION_RE.match(path.name)
        if m is None:
            raise UserDbError(f"migration file name {path.name!r} is not NNNN_<name>.sql")
        found.append(Migration(int(m.group(1)), m.group(2), path))
    versions = [m.version for m in found]
    if versions != list(range(1, len(found) + 1)):
        raise UserDbError(f"migration versions must run 1..n with no gaps, got {versions}")
    return found


def connect(path: Path) -> sqlite3.Connection:
    """A connection with WAL, foreign keys on and a busy timeout. One per thread or request."""
    con = sqlite3.connect(path, timeout=BUSY_TIMEOUT_MS / 1000, isolation_level=None)
    con.row_factory = sqlite3.Row
    con.execute(f"PRAGMA busy_timeout = {BUSY_TIMEOUT_MS}")
    con.execute("PRAGMA foreign_keys = ON")
    # REPLACE's implicit delete must fire the insert-only DELETE triggers (principle 12).
    con.execute("PRAGMA recursive_triggers = ON")
    mode = con.execute("PRAGMA journal_mode = WAL").fetchone()[0]
    if str(mode).lower() != "wal":
        con.close()
        raise UserDbError(f"{path}: could not switch to WAL (journal_mode={mode})")
    return con


def schema_version(con: sqlite3.Connection) -> int:
    con.execute(SCHEMA_MIGRATIONS_DDL)
    row = con.execute("SELECT MAX(version) FROM schema_migrations").fetchone()
    return int(row[0] or 0)


def migrate(
    con: sqlite3.Connection,
    folder: Path = MIGRATIONS_DIR,
    target: int = USER_SCHEMA_VERSION,
) -> list[int]:
    """Apply every migration above the database's version, up to `target`. Returns those applied."""
    available = migrations(folder)
    if len(available) < target:
        raise UserDbError(f"USER_SCHEMA_VERSION is {target} but only {len(available)} migrations")
    current = schema_version(con)
    if current > target:
        raise UserDbError(
            f"user.sqlite is at schema {current}, newer than this code ({target}). "
            "Update Glint; the user database is never downgraded."
        )
    applied: list[int] = []
    for m in available[current:target]:
        try:
            con.execute("BEGIN IMMEDIATE")
            if schema_version(con) >= m.version:  # another process got here first
                con.execute("ROLLBACK")
                continue
            for statement in _statements(m.path.read_text()):
                con.execute(statement)
            con.execute(
                "INSERT INTO schema_migrations (version, name, applied_at) VALUES (?, ?, ?)",
                (m.version, m.name, now_utc()),
            )
            con.execute("COMMIT")
        except Exception:
            if con.in_transaction:
                con.execute("ROLLBACK")
            raise
        applied.append(m.version)
    return applied


def _statements(script: str) -> list[str]:
    """Split a migration into statements (executescript would commit our transaction)."""
    out: list[str] = []
    buf = ""
    for line in script.splitlines(keepends=True):
        stripped = line.strip()
        if not buf and (not stripped or stripped.startswith("--")):
            continue
        buf += line
        if sqlite3.complete_statement(buf):
            out.append(buf.strip())
            buf = ""
    if buf.strip():
        raise UserDbError("migration ends with an incomplete statement")
    return out


def _owner(row: sqlite3.Row) -> OwnerRow:
    return OwnerRow(
        id=row["id"],
        name=row["name"],
        is_local=bool(row["is_local"]),
        settings_json=orjson.loads(row["settings_json"]),
        created_at=datetime.fromisoformat(row["created_at"]),
    )


def local_owner(con: sqlite3.Connection) -> OwnerRow:
    """The local owner, created on first use. Exactly one exists."""
    con.execute("BEGIN IMMEDIATE")
    try:
        row = con.execute("SELECT * FROM owners WHERE is_local = 1 ORDER BY created_at").fetchone()
        if row is None:
            con.execute(
                "INSERT INTO owners (id, name, is_local, settings_json, created_at)"
                " VALUES (?, ?, 1, '{}', ?)",
                (new_id(), LOCAL_OWNER_NAME, now_utc()),
            )
            row = con.execute("SELECT * FROM owners WHERE is_local = 1").fetchone()
        con.execute("COMMIT")
    except Exception:
        con.execute("ROLLBACK")
        raise
    return _owner(row)


class UserDatabase:
    """The user database at one path: migrated and given its owner once per process."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._lock = threading.Lock()
        self._owner: OwnerRow | None = None

    def ensure(self) -> OwnerRow:
        """Create the file if needed, migrate it and return the local owner. Idempotent."""
        with self._lock:
            if self._owner is None:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                con = connect(self.path)
                try:
                    migrate(con)
                    self._owner = local_owner(con)
                finally:
                    con.close()
            return self._owner

    def connect(self) -> sqlite3.Connection:
        self.ensure()
        return connect(self.path)
