"""Repositories for WT-12's tables: saved screens, watchlists, layouts and owner settings.

Every repository is built for one owner, and every statement it runs filters by that owner's
id (PLAN.md D4, §7 "owner scoping"). A row that belongs to another owner looks exactly like a
row that doesn't exist. Deleting a whole screen or watchlist needs its exact name as a
confirmation; the API passes the `confirm` query parameter straight through.

Connections come from `UserDatabase.connect()` in autocommit mode; multi-statement writes run
inside `BEGIN IMMEDIATE` so the API and the scheduled fund run never interleave half a change.
"""

import sqlite3
from collections.abc import Generator
from contextlib import contextmanager
from datetime import datetime
from typing import Any

import orjson

from glint.contracts.user import (
    LayoutRow,
    SavedScreenRow,
    ScreenRunRow,
    WatchlistItemRow,
    WatchlistRow,
)
from glint.core.errors import GlintError
from glint.user.db import new_id, now_utc
from glint.user.runs import Evaluation, diff


class NotFoundError(GlintError):
    """No row with that id for this owner (another owner's row counts as missing)."""

    code = "NOT_FOUND"

    def __init__(self, kind: str, key: str) -> None:
        super().__init__(f"no {kind} {key!r}")
        self.kind = kind
        self.key = key


class ConfirmationError(GlintError):
    """A delete whose confirmation doesn't match the name of what it would delete."""

    code = "CONFIRMATION_REQUIRED"


def _dumps(value: Any) -> str:
    return orjson.dumps(value, option=orjson.OPT_SORT_KEYS).decode()


def _loads(text: str) -> Any:
    return orjson.loads(text)


@contextmanager
def write(con: sqlite3.Connection) -> Generator[sqlite3.Connection]:
    """One write transaction (BEGIN IMMEDIATE takes the write lock up front)."""
    con.execute("BEGIN IMMEDIATE")
    try:
        yield con
    except BaseException:
        con.execute("ROLLBACK")
        raise
    con.execute("COMMIT")


def _confirm(kind: str, name: str, confirm: str | None) -> None:
    if confirm != name:
        raise ConfirmationError(
            f"deleting {kind} {name!r} removes it for good: repeat its exact name as `confirm`"
        )


class _OwnerScoped:
    def __init__(self, con: sqlite3.Connection, owner_id: str) -> None:
        self.con = con
        self.owner_id = owner_id


# --- saved screens -------------------------------------------------------------------------------


def _screen(row: sqlite3.Row) -> SavedScreenRow:
    return SavedScreenRow(
        id=row["id"],
        owner_id=row["owner_id"],
        name=row["name"],
        screen_json=_loads(row["screen_json"]),
        created_at=datetime.fromisoformat(row["created_at"]),
        updated_at=datetime.fromisoformat(row["updated_at"]),
    )


class SavedScreens(_OwnerScoped):
    """Save, list, rename, replace, duplicate and delete saved screens."""

    def all(self) -> list[SavedScreenRow]:
        rows = self.con.execute(
            "SELECT * FROM saved_screens WHERE owner_id = ? ORDER BY created_at, rowid",
            (self.owner_id,),
        ).fetchall()
        return [_screen(r) for r in rows]

    def get(self, screen_id: str) -> SavedScreenRow:
        row = self.con.execute(
            "SELECT * FROM saved_screens WHERE id = ? AND owner_id = ?",
            (screen_id, self.owner_id),
        ).fetchone()
        if row is None:
            raise NotFoundError("saved screen", screen_id)
        return _screen(row)

    def create(self, name: str, screen: dict[str, Any]) -> SavedScreenRow:
        now = now_utc()
        screen_id = new_id()
        with write(self.con):
            self.con.execute(
                "INSERT INTO saved_screens (id, owner_id, name, screen_json, created_at,"
                " updated_at) VALUES (?, ?, ?, ?, ?, ?)",
                (screen_id, self.owner_id, name, _dumps(screen), now, now),
            )
        return self.get(screen_id)

    def create_many(self, screens: list[tuple[str, dict[str, Any]]]) -> list[SavedScreenRow]:
        """Create several screens in one transaction (an import): all of them or none."""
        now = now_utc()
        ids = [new_id() for _ in screens]
        with write(self.con):
            self.con.executemany(
                "INSERT INTO saved_screens (id, owner_id, name, screen_json, created_at,"
                " updated_at) VALUES (?, ?, ?, ?, ?, ?)",
                [
                    (sid, self.owner_id, name, _dumps(screen), now, now)
                    for sid, (name, screen) in zip(ids, screens, strict=True)
                ],
            )
        return [self.get(sid) for sid in ids]

    def replace(self, screen_id: str, name: str, screen: dict[str, Any]) -> SavedScreenRow:
        with write(self.con):
            cur = self.con.execute(
                "UPDATE saved_screens SET name = ?, screen_json = ?, updated_at = ?"
                " WHERE id = ? AND owner_id = ?",
                (name, _dumps(screen), now_utc(), screen_id, self.owner_id),
            )
        if cur.rowcount == 0:
            raise NotFoundError("saved screen", screen_id)
        return self.get(screen_id)

    def rename(self, screen_id: str, name: str) -> SavedScreenRow:
        with write(self.con):
            cur = self.con.execute(
                "UPDATE saved_screens SET name = ?, updated_at = ? WHERE id = ? AND owner_id = ?",
                (name, now_utc(), screen_id, self.owner_id),
            )
        if cur.rowcount == 0:
            raise NotFoundError("saved screen", screen_id)
        return self.get(screen_id)

    def duplicate(self, screen_id: str) -> SavedScreenRow:
        """A copy named "<name> (copy)". Runs stay with the original."""
        original = self.get(screen_id)
        return self.create(f"{original.name} (copy)", original.screen_json)

    def delete(self, screen_id: str, confirm: str | None) -> None:
        """Delete a screen and its runs, only if `confirm` is the screen's exact name."""
        original = self.get(screen_id)
        _confirm("saved screen", original.name, confirm)
        with write(self.con):
            self.con.execute(
                "DELETE FROM screen_runs WHERE screen_id = ? AND owner_id = ?",
                (screen_id, self.owner_id),
            )
            self.con.execute(
                "DELETE FROM saved_screens WHERE id = ? AND owner_id = ?",
                (screen_id, self.owner_id),
            )


# --- watchlists ----------------------------------------------------------------------------------


def _watchlist(row: sqlite3.Row) -> WatchlistRow:
    return WatchlistRow(
        id=row["id"],
        owner_id=row["owner_id"],
        name=row["name"],
        created_at=datetime.fromisoformat(row["created_at"]),
    )


def _item(row: sqlite3.Row) -> WatchlistItemRow:
    return WatchlistItemRow(
        owner_id=row["owner_id"],
        watchlist_id=row["watchlist_id"],
        ticker=row["ticker"],
        note=row["note"],
        added_at=datetime.fromisoformat(row["added_at"]),
    )


def normalize_ticker(ticker: str) -> str:
    return ticker.strip().upper()


class Watchlists(_OwnerScoped):
    """Create, list, rename and delete watchlists; add, note and remove tickers."""

    def all(self) -> list[WatchlistRow]:
        rows = self.con.execute(
            "SELECT * FROM watchlists WHERE owner_id = ? ORDER BY created_at, rowid",
            (self.owner_id,),
        ).fetchall()
        return [_watchlist(r) for r in rows]

    def get(self, watchlist_id: str) -> WatchlistRow:
        row = self.con.execute(
            "SELECT * FROM watchlists WHERE id = ? AND owner_id = ?",
            (watchlist_id, self.owner_id),
        ).fetchone()
        if row is None:
            raise NotFoundError("watchlist", watchlist_id)
        return _watchlist(row)

    def items(self, watchlist_id: str) -> list[WatchlistItemRow]:
        self.get(watchlist_id)
        rows = self.con.execute(
            "SELECT * FROM watchlist_items WHERE watchlist_id = ? AND owner_id = ?"
            " ORDER BY added_at, ticker",
            (watchlist_id, self.owner_id),
        ).fetchall()
        return [_item(r) for r in rows]

    def create(self, name: str) -> WatchlistRow:
        watchlist_id = new_id()
        with write(self.con):
            self.con.execute(
                "INSERT INTO watchlists (id, owner_id, name, created_at) VALUES (?, ?, ?, ?)",
                (watchlist_id, self.owner_id, name, now_utc()),
            )
        return self.get(watchlist_id)

    def rename(self, watchlist_id: str, name: str) -> WatchlistRow:
        with write(self.con):
            cur = self.con.execute(
                "UPDATE watchlists SET name = ? WHERE id = ? AND owner_id = ?",
                (name, watchlist_id, self.owner_id),
            )
        if cur.rowcount == 0:
            raise NotFoundError("watchlist", watchlist_id)
        return self.get(watchlist_id)

    def delete(self, watchlist_id: str, confirm: str | None) -> None:
        """Delete a watchlist and its items, only if `confirm` is its exact name."""
        original = self.get(watchlist_id)
        _confirm("watchlist", original.name, confirm)
        with write(self.con):
            self.con.execute(
                "DELETE FROM watchlist_items WHERE watchlist_id = ? AND owner_id = ?",
                (watchlist_id, self.owner_id),
            )
            self.con.execute(
                "DELETE FROM watchlists WHERE id = ? AND owner_id = ?",
                (watchlist_id, self.owner_id),
            )

    def add(self, watchlist_id: str, ticker: str, note: str | None = None) -> WatchlistItemRow:
        """Add a ticker. Adding one already there keeps its date and replaces the note only if
        a new note is given."""
        self.get(watchlist_id)
        ticker = normalize_ticker(ticker)
        with write(self.con):
            self.con.execute(
                "INSERT INTO watchlist_items (owner_id, watchlist_id, ticker, note, added_at)"
                " VALUES (?, ?, ?, ?, ?) ON CONFLICT (watchlist_id, ticker) DO UPDATE SET"
                " note = COALESCE(excluded.note, watchlist_items.note)"
                " WHERE watchlist_items.owner_id = excluded.owner_id",
                (self.owner_id, watchlist_id, ticker, note, now_utc()),
            )
        return self._item(watchlist_id, ticker)

    def note(self, watchlist_id: str, ticker: str, note: str | None) -> WatchlistItemRow:
        """Set or clear (None) one ticker's note."""
        self.get(watchlist_id)
        ticker = normalize_ticker(ticker)
        with write(self.con):
            cur = self.con.execute(
                "UPDATE watchlist_items SET note = ?"
                " WHERE watchlist_id = ? AND ticker = ? AND owner_id = ?",
                (note, watchlist_id, ticker, self.owner_id),
            )
        if cur.rowcount == 0:
            raise NotFoundError("watchlist item", ticker)
        return self._item(watchlist_id, ticker)

    def remove(self, watchlist_id: str, ticker: str) -> None:
        """Remove one ticker (no confirmation: it's one row the user can add back)."""
        self.get(watchlist_id)
        ticker = normalize_ticker(ticker)
        with write(self.con):
            cur = self.con.execute(
                "DELETE FROM watchlist_items"
                " WHERE watchlist_id = ? AND ticker = ? AND owner_id = ?",
                (watchlist_id, ticker, self.owner_id),
            )
        if cur.rowcount == 0:
            raise NotFoundError("watchlist item", ticker)

    def _item(self, watchlist_id: str, ticker: str) -> WatchlistItemRow:
        row = self.con.execute(
            "SELECT * FROM watchlist_items WHERE watchlist_id = ? AND ticker = ? AND owner_id = ?",
            (watchlist_id, ticker, self.owner_id),
        ).fetchone()
        if row is None:
            raise NotFoundError("watchlist item", ticker)
        return _item(row)


# --- layouts and settings ------------------------------------------------------------------------


class Layouts(_OwnerScoped):
    """One saved layout per owner and page; none until the owner saves one."""

    def get(self, page: str) -> LayoutRow | None:
        row = self.con.execute(
            "SELECT * FROM layouts WHERE owner_id = ? AND page = ?", (self.owner_id, page)
        ).fetchone()
        if row is None:
            return None
        return LayoutRow(
            id=row["id"],
            owner_id=row["owner_id"],
            page=row["page"],
            layout_json=_loads(row["layout_json"]),
            updated_at=datetime.fromisoformat(row["updated_at"]),
        )

    def put(self, page: str, layout: dict[str, Any]) -> LayoutRow:
        with write(self.con):
            self.con.execute(
                "INSERT INTO layouts (id, owner_id, page, layout_json, updated_at)"
                " VALUES (?, ?, ?, ?, ?) ON CONFLICT (owner_id, page) DO UPDATE SET"
                " layout_json = excluded.layout_json, updated_at = excluded.updated_at",
                (new_id(), self.owner_id, page, _dumps(layout), now_utc()),
            )
        saved = self.get(page)
        assert saved is not None
        return saved


class OwnerSettings(_OwnerScoped):
    """`owners.settings_json` for this owner: the theme today, more keys later."""

    def get(self) -> dict[str, Any]:
        row = self.con.execute(
            "SELECT settings_json FROM owners WHERE id = ?", (self.owner_id,)
        ).fetchone()
        if row is None:
            raise NotFoundError("owner", self.owner_id)
        return dict(_loads(row["settings_json"]))

    def update(self, values: dict[str, Any]) -> dict[str, Any]:
        """Merge `values` into the stored settings; keys not given are kept."""
        with write(self.con):
            row = self.con.execute(
                "SELECT settings_json FROM owners WHERE id = ?", (self.owner_id,)
            ).fetchone()
            if row is None:
                raise NotFoundError("owner", self.owner_id)
            merged = {**_loads(row["settings_json"]), **values}
            self.con.execute(
                "UPDATE owners SET settings_json = ? WHERE id = ?", (_dumps(merged), self.owner_id)
            )
        return merged


# --- screen runs (needs USER_SCHEMA_VERSION 2: screen_hash, detail_json, diff_json) -------------

DETAIL_KEPT_RUNS = 2  # run detail kept on the latest N runs per screen (docs/decisions/WT-12.md)


def _run(row: sqlite3.Row, *, with_detail: bool = False) -> ScreenRunRow:
    return ScreenRunRow(
        id=row["id"],
        owner_id=row["owner_id"],
        screen_id=row["screen_id"],
        build_id=row["build_id"],
        tickers_json=_loads(row["tickers_json"]),
        counts_json=_loads(row["counts_json"]),
        run_at=datetime.fromisoformat(row["run_at"]),
        screen_hash=row["screen_hash"],
        detail_json=_loads(row["detail_json"]) if with_detail and row["detail_json"] else None,
        diff_json=_loads(row["diff_json"]) if row["diff_json"] else None,
        ranked_json=_loads(row["ranked_json"]) if row["ranked_json"] else None,
    )


class ScreenRuns(_OwnerScoped):
    """One run per saved screen and build: tickers, counts, the detail the next diff needs, and
    the diff against the run before (stored, so it survives the old build being pruned)."""

    def _screen(self, screen_id: str) -> None:
        SavedScreens(self.con, self.owner_id).get(screen_id)  # NotFound for others' screens

    def all(self, screen_id: str) -> list[ScreenRunRow]:
        """Newest first, without detail."""
        self._screen(screen_id)
        rows = self.con.execute(
            "SELECT * FROM screen_runs WHERE screen_id = ? AND owner_id = ?"
            " ORDER BY run_at DESC, rowid DESC",
            (screen_id, self.owner_id),
        ).fetchall()
        return [_run(r) for r in rows]

    def latest(self, screen_id: str) -> ScreenRunRow | None:
        runs = self.all(screen_id)
        return runs[0] if runs else None

    def latest_matching(self, screen_id: str, screen_hash: str) -> ScreenRunRow | None:
        """The newest run made with these filters and universe (membership hash). After an
        edit, an older run describes a different screen, so it isn't this screen's last run."""
        self._screen(screen_id)
        row = self.con.execute(
            "SELECT * FROM screen_runs WHERE screen_id = ? AND screen_hash = ? AND owner_id = ?"
            " ORDER BY run_at DESC, rowid DESC LIMIT 1",
            (screen_id, screen_hash, self.owner_id),
        ).fetchone()
        return _run(row) if row is not None else None

    def on_build(self, screen_id: str, build_id: str) -> ScreenRunRow | None:
        row = self.con.execute(
            "SELECT * FROM screen_runs WHERE screen_id = ? AND build_id = ? AND owner_id = ?",
            (screen_id, build_id, self.owner_id),
        ).fetchone()
        return _run(row) if row is not None else None

    def record(self, screen_id: str, ev: Evaluation) -> ScreenRunRow:
        """Store `ev` as this screen's run on `ev.build_id`, with its diff against the latest
        run on another build. Idempotent: the same build and the same membership hash return
        the stored run. A re-run after the screen's filters changed replaces that build's run
        in place (UNIQUE (screen_id, build_id)). The screen is checked inside the write
        transaction, so a delete that lands while the screen was being evaluated gives
        NotFound, not a foreign-key error."""
        with write(self.con):
            self._screen(screen_id)
            existing = self.con.execute(
                "SELECT * FROM screen_runs WHERE screen_id = ? AND build_id = ? AND owner_id = ?",
                (screen_id, ev.build_id, self.owner_id),
            ).fetchone()
            if existing is not None and existing["screen_hash"] == ev.screen_hash:
                return _run(existing)
            prev = self.con.execute(
                "SELECT * FROM screen_runs WHERE screen_id = ? AND build_id <> ? AND owner_id = ?"
                " ORDER BY run_at DESC, rowid DESC LIMIT 1",
                (screen_id, ev.build_id, self.owner_id),
            ).fetchone()
            if prev is None:
                d = diff(screen_id, ev, None)
            elif prev["detail_json"]:
                previous = Evaluation(
                    build_id=prev["build_id"],
                    screen_hash=prev["screen_hash"],
                    tickers=_loads(prev["tickers_json"]),
                    universe_count=int(_loads(prev["counts_json"])["universe"]),
                    detail=_loads(prev["detail_json"]),
                )
                d = diff(screen_id, ev, previous)
            else:
                previous_run = (prev["build_id"], prev["screen_hash"], _loads(prev["tickers_json"]))
                d = diff(screen_id, ev, None, previous_run=previous_run)
            counts = {"universe": ev.universe_count, "total": len(ev.tickers)}
            self.con.execute(
                "INSERT INTO screen_runs (id, owner_id, screen_id, build_id, tickers_json,"
                " counts_json, run_at, screen_hash, detail_json, diff_json, ranked_json)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
                " ON CONFLICT (screen_id, build_id) DO UPDATE SET"
                " tickers_json = excluded.tickers_json, counts_json = excluded.counts_json,"
                " run_at = excluded.run_at, screen_hash = excluded.screen_hash,"
                " detail_json = excluded.detail_json, diff_json = excluded.diff_json,"
                " ranked_json = excluded.ranked_json"
                " WHERE screen_runs.owner_id = excluded.owner_id",
                (
                    new_id(),
                    self.owner_id,
                    screen_id,
                    ev.build_id,
                    _dumps(ev.tickers),
                    _dumps(counts),
                    now_utc(),
                    ev.screen_hash,
                    _dumps(ev.detail),
                    _dumps(d),
                    None if ev.ranked is None else _dumps(ev.ranked),
                ),
            )
            self.con.execute(
                "UPDATE screen_runs SET detail_json = NULL"
                " WHERE screen_id = ? AND owner_id = ? AND detail_json IS NOT NULL AND id NOT IN"
                " (SELECT id FROM screen_runs WHERE screen_id = ? AND owner_id = ?"
                "  ORDER BY run_at DESC, rowid DESC LIMIT ?)",
                (screen_id, self.owner_id, screen_id, self.owner_id, DETAIL_KEPT_RUNS),
            )
            row = self.con.execute(
                "SELECT * FROM screen_runs WHERE screen_id = ? AND build_id = ? AND owner_id = ?",
                (screen_id, ev.build_id, self.owner_id),
            ).fetchone()
        return _run(row)
