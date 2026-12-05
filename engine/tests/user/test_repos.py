"""WT-12 repositories on a temp user.sqlite: CRUD, confirmations, and owner scoping."""

import re
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from pathlib import Path
from typing import Any

import pytest

from glint.user import repos
from glint.user.db import UserDatabase, new_id, now_utc
from glint.user.repos import (
    ConfirmationError,
    Layouts,
    NotFoundError,
    OwnerSettings,
    SavedScreens,
    Watchlists,
)

SCREEN: dict[str, Any] = {"dsl_version": 1, "filters": None}


@pytest.fixture
def con(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    db = UserDatabase(tmp_path / "user.sqlite")
    with closing(db.connect()) as c:
        yield c


@pytest.fixture
def owner(con: sqlite3.Connection) -> str:
    return con.execute("SELECT id FROM owners WHERE is_local = 1").fetchone()[0]


@pytest.fixture
def other(con: sqlite3.Connection) -> str:
    """A second owner, as a multi-user Glint would have (D14)."""
    oid = new_id()
    con.execute(
        "INSERT INTO owners (id, name, is_local, settings_json, created_at)"
        " VALUES (?, 'someone else', 0, '{}', ?)",
        (oid, now_utc()),
    )
    return oid


# --- saved screens -------------------------------------------------------------------------------


def test_screen_crud(con: sqlite3.Connection, owner: str) -> None:
    s = SavedScreens(con, owner)
    a = s.create("Quality", SCREEN)
    assert a.name == "Quality" and a.screen_json == SCREEN and a.owner_id == owner
    renamed = s.rename(a.id, "Quality v2")
    assert renamed.name == "Quality v2" and renamed.created_at == a.created_at
    assert renamed.updated_at >= a.updated_at
    replaced = s.replace(a.id, "Q", {**SCREEN, "limit": 10})
    assert replaced.screen_json["limit"] == 10
    copy = s.duplicate(a.id)
    assert copy.id != a.id and copy.name == "Q (copy)" and copy.screen_json == replaced.screen_json
    assert [x.id for x in s.all()] == [a.id, copy.id]


def test_screen_delete_needs_the_exact_name(con: sqlite3.Connection, owner: str) -> None:
    s = SavedScreens(con, owner)
    a = s.create("Mine", SCREEN)
    con.execute(
        "INSERT INTO screen_runs (id, owner_id, screen_id, build_id, tickers_json, counts_json,"
        " run_at) VALUES (?, ?, ?, 'b1', '[]', '{}', ?)",
        (new_id(), owner, a.id, now_utc()),
    )
    for wrong in (None, "", "mine", "Mine "):
        with pytest.raises(ConfirmationError):
            s.delete(a.id, wrong)
    assert s.get(a.id).name == "Mine"
    s.delete(a.id, "Mine")
    with pytest.raises(NotFoundError):
        s.get(a.id)
    assert con.execute("SELECT count(*) FROM screen_runs").fetchone()[0] == 0


def test_unknown_screen(con: sqlite3.Connection, owner: str) -> None:
    s = SavedScreens(con, owner)
    for call in (
        lambda: s.get("nope"),
        lambda: s.rename("nope", "x"),
        lambda: s.replace("nope", "x", SCREEN),
        lambda: s.duplicate("nope"),
        lambda: s.delete("nope", "x"),
    ):
        with pytest.raises(NotFoundError):
            call()


# --- watchlists ----------------------------------------------------------------------------------


def test_watchlist_items(con: sqlite3.Connection, owner: str) -> None:
    w = Watchlists(con, owner)
    wl = w.create("Watch")
    first = w.add(wl.id, " aapl ", "services margin")
    assert first.ticker == "AAPL" and first.note == "services margin"
    again = w.add(wl.id, "AAPL")  # re-adding keeps the date and the note
    assert again.added_at == first.added_at and again.note == "services margin"
    assert w.add(wl.id, "AAPL", "new note").note == "new note"
    w.add(wl.id, "msft")
    assert w.note(wl.id, "msft", "cloud").note == "cloud"
    assert w.note(wl.id, "MSFT", None).note is None
    assert [i.ticker for i in w.items(wl.id)] == ["AAPL", "MSFT"]
    w.remove(wl.id, "aapl")
    assert [i.ticker for i in w.items(wl.id)] == ["MSFT"]
    with pytest.raises(NotFoundError):
        w.remove(wl.id, "AAPL")
    with pytest.raises(NotFoundError):
        w.note(wl.id, "AAPL", "x")
    assert w.rename(wl.id, "Watch 2").name == "Watch 2"


def test_watchlist_delete_needs_the_exact_name(con: sqlite3.Connection, owner: str) -> None:
    w = Watchlists(con, owner)
    wl = w.create("Watch")
    w.add(wl.id, "AAPL")
    with pytest.raises(ConfirmationError):
        w.delete(wl.id, None)
    w.delete(wl.id, "Watch")
    assert w.all() == []
    assert con.execute("SELECT count(*) FROM watchlist_items").fetchone()[0] == 0


# --- layouts and settings ------------------------------------------------------------------------


def test_layout_and_settings(con: sqlite3.Connection, owner: str) -> None:
    lay = Layouts(con, owner)
    assert lay.get("dashboard") is None
    first = lay.put("dashboard", {"panels": [{"id": "nav", "x": 0, "y": 0, "w": 6, "h": 4}]})
    second = lay.put("dashboard", {"panels": []})
    assert second.id == first.id and second.layout_json == {"panels": []}
    st = OwnerSettings(con, owner)
    assert st.get() == {}
    assert st.update({"theme": "assay"}) == {"theme": "assay"}
    assert st.update({"other": 1}) == {"theme": "assay", "other": 1}


# --- owner scoping -------------------------------------------------------------------------------


def test_another_owners_rows_are_invisible(con: sqlite3.Connection, owner: str, other: str) -> None:
    mine_s, theirs_s = SavedScreens(con, owner), SavedScreens(con, other)
    mine_w, theirs_w = Watchlists(con, owner), Watchlists(con, other)
    screen = mine_s.create("Mine", SCREEN)
    wl = mine_w.create("Mine")
    mine_w.add(wl.id, "AAPL")
    Layouts(con, owner).put("dashboard", {"panels": []})
    OwnerSettings(con, owner).update({"theme": "assay"})

    assert theirs_s.all() == [] and theirs_w.all() == []
    assert Layouts(con, other).get("dashboard") is None
    assert OwnerSettings(con, other).get() == {}
    for call in (
        lambda: theirs_s.get(screen.id),
        lambda: theirs_s.rename(screen.id, "x"),
        lambda: theirs_s.replace(screen.id, "x", SCREEN),
        lambda: theirs_s.duplicate(screen.id),
        lambda: theirs_s.delete(screen.id, "Mine"),
        lambda: theirs_w.get(wl.id),
        lambda: theirs_w.items(wl.id),
        lambda: theirs_w.rename(wl.id, "x"),
        lambda: theirs_w.delete(wl.id, "Mine"),
        lambda: theirs_w.add(wl.id, "MSFT"),
        lambda: theirs_w.note(wl.id, "AAPL", "x"),
        lambda: theirs_w.remove(wl.id, "AAPL"),
    ):
        with pytest.raises(NotFoundError):
            call()
    # Nothing of mine changed.
    assert mine_s.get(screen.id).name == "Mine"
    assert mine_w.get(wl.id).name == "Mine"
    assert [i.ticker for i in mine_w.items(wl.id)] == ["AAPL"]


TABLES = ("saved_screens", "screen_runs", "watchlists", "watchlist_items", "layouts")


def test_every_repository_statement_filters_by_owner() -> None:
    """Static check: every SQL string in repos.py that reads or writes a WT-12 table names
    owner_id, and the owners table is only touched by id."""
    source = Path(repos.__file__).read_text()
    statements = re.findall(r'"((?:SELECT|UPDATE|DELETE|INSERT)[^"]*(?:"\s*"[^"]*)*)"', source)
    assert statements, "found the SQL"
    for raw in statements:
        sql = re.sub(r'"\s*"', "", raw)
        if any(f" {t} " in f" {sql} " or f" {t}(" in sql for t in TABLES):
            assert "owner_id" in sql, sql
        if " owners " in f" {sql} ":
            assert "WHERE id = ?" in sql, sql
