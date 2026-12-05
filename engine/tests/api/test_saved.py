"""v1 (WT-12) routes: saved screens, runs and diffs, export/import, watchlists, owner scoping."""

# Starlette's TestClient is untyped without the optional httpx2 package.
# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false
import shutil
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import duckdb
import pytest
from fastapi.testclient import TestClient

from glint.api.app import create_app
from glint.api.build import BuildManager
from glint.api.owner import current_owner
from glint.contracts.metrics import MetricRegistry
from glint.contracts.user import OwnerRow
from glint.core.paths import Paths
from glint.user.db import UserDatabase
from tests.api.conftest import point_at, write_test_build

ROIC = {"filters": {"op": "and", "children": [{"metric": "roic", "cmp": "gte", "value": 0.15}]}}


@pytest.fixture
def data(tmp_path: Path) -> Path:
    return tmp_path / "data"


@pytest.fixture
def client(tmp_path: Path, data: Path) -> TestClient:
    manager = BuildManager(Paths(raw_dir=tmp_path / "raw", db_dir=data), check_interval=0)
    return TestClient(create_app(manager, user_db=UserDatabase(data / "user.sqlite")))


@pytest.fixture
def built(data: Path, live_registry: MetricRegistry) -> Path:
    return write_test_build(data, "b1", live_registry)


def save(client: TestClient, name: str = "ROIC", screen: dict[str, Any] = ROIC) -> dict[str, Any]:
    r = client.post("/api/screens", json={"name": name, "screen": screen})
    assert r.status_code == 201, r.text
    return r.json()


# --- saved screens -------------------------------------------------------------------------------


@pytest.mark.usefixtures("built")
def test_screen_crud_and_delete_confirmation(client: TestClient) -> None:
    s = save(client)
    assert s["name"] == "ROIC" and s["last_run"] is None
    assert s["screen"]["filters"]["children"][0]["metric"] == "roic"
    sid = s["id"]
    assert client.get(f"/api/screens/{sid}").json()["id"] == sid

    renamed = client.patch(f"/api/screens/{sid}", json={"name": "Quality"}).json()
    assert renamed["name"] == "Quality" and renamed["created"] == s["created"]
    edited = {**ROIC, "limit": 10}
    replaced = client.put(f"/api/screens/{sid}", json={"name": "Q", "screen": edited}).json()
    assert replaced["screen"]["limit"] == 10 and replaced["name"] == "Q"
    copy = client.post(f"/api/screens/{sid}/duplicate")
    assert copy.status_code == 201 and copy.json()["name"] == "Q (copy)"

    missing = client.delete(f"/api/screens/{sid}")
    assert missing.status_code == 422 and missing.json()["error"] == "INVALID_REQUEST"
    wrong = client.delete(f"/api/screens/{sid}", params={"confirm": "q"})
    assert wrong.status_code == 409 and wrong.json()["error"] == "CONFIRMATION_REQUIRED"
    assert client.delete(f"/api/screens/{sid}", params={"confirm": "Q"}).status_code == 204
    gone = client.get(f"/api/screens/{sid}")
    assert gone.status_code == 404 and gone.json()["error"] == "UNKNOWN_SCREEN"
    assert [x["name"] for x in client.get("/api/screens").json()["screens"]] == ["Q (copy)"]


def test_bad_bodies_are_422_invalid_request(client: TestClient) -> None:
    r = client.post("/api/screens", json={"name": "", "screen": ROIC})
    assert r.status_code == 422 and r.json()["error"] == "INVALID_REQUEST"
    r = client.post("/api/screens", json={"name": "x", "screen": {"limit": 5000}})
    assert r.status_code == 422 and r.json()["error"] == "INVALID_REQUEST"


def test_unknown_screen_everywhere(client: TestClient) -> None:
    for method, url in [
        ("GET", "/api/screens/nope"),
        ("PATCH", "/api/screens/nope"),
        ("POST", "/api/screens/nope/duplicate"),
        ("GET", "/api/screens/nope/runs"),
        ("DELETE", "/api/screens/nope?confirm=x"),
    ]:
        body = {"name": "x"} if method == "PATCH" else None
        r = client.request(method, url, json=body)
        assert r.status_code == 404 and r.json()["error"] == "UNKNOWN_SCREEN", (method, url)


# --- runs and diffs ------------------------------------------------------------------------------


def test_runs_and_the_diff_across_two_builds(client: TestClient, data: Path, built: Path) -> None:
    sid = save(client)["id"]
    # Listing runs every screen that has no run on the current build.
    [listed] = client.get("/api/screens").json()["screens"]
    first = listed["last_run"]
    assert first["build_id"] == "b1" and first["total"] == len(first["tickers"]) > 0
    again = client.post(f"/api/screens/{sid}/runs").json()["run"]
    assert again["id"] == first["id"], "same build, same filters: the stored run"
    d1 = client.get(f"/api/screens/{sid}/diff").json()["diff"]
    assert d1["previous_build_id"] is None and d1["entered"] == [] and d1["left"] == []

    # Plant the changes in a copy of b1 and make it current as b2.
    engine = client.post("/api/screen", json={**ROIC, "limit": 1000}).json()
    leaver = engine["results"][0]
    enterer = next(nm for nm in engine["near_misses"] if nm["value"] is not None)
    b2 = data / "builds" / "b2.duckdb"
    shutil.copy(built, b2)
    with duckdb.connect(str(b2)) as con:
        con.execute("UPDATE build_meta SET value = 'b2' WHERE key = 'build_id'")
        con.execute("UPDATE metrics_snapshot SET roic = 0.11 WHERE cik = ?", [leaver["cik"]])
        con.execute("UPDATE metrics_snapshot SET roic = 0.42 WHERE cik = ?", [enterer["cik"]])
    point_at(data, "b2")

    r = client.get(f"/api/screens/{sid}/diff")
    assert r.status_code == 200, r.text
    body = r.json()
    d = body["diff"]
    assert body["build_id"] == "b2" and d["build_id"] == "b2"
    assert d["previous_build_id"] == "b1" and d["comparable"] is True
    [entered], [left] = d["entered"], d["left"]
    assert entered["ticker"] == enterer["ticker"] and entered["cause"] == "filters"
    [change] = entered["changes"]
    assert change["filter_path"] == ["filters", "children", 0] and change["metric"] == "roic"
    assert change["before"] == {"passed": False, "value": enterer["value"], "threshold": 0.15,
                                "note": None}  # fmt: skip
    assert change["after"] == {"passed": True, "value": 0.42, "threshold": 0.15, "note": None}
    assert left["ticker"] == leaver["ticker"]
    assert left["changes"][0]["after"] == {"passed": False, "value": 0.11, "threshold": 0.15,
                                           "note": None}  # fmt: skip
    runs = client.get(f"/api/screens/{sid}/runs").json()["runs"]
    assert [x["build_id"] for x in runs] == ["b2", "b1"]


@pytest.mark.usefixtures("built")
def test_a_screen_that_no_longer_fits_the_build(client: TestClient) -> None:
    bad = {"filters": {"op": "and", "children": [{"metric": "nope", "cmp": "gte", "value": 1}]}}
    sid = save(client, "Bad", bad)["id"]
    [listed] = client.get("/api/screens").json()["screens"]
    assert listed["id"] == sid and listed["last_run"] is None
    r = client.post(f"/api/screens/{sid}/runs")
    assert r.status_code == 422 and r.json()["error"] == "INVALID_SCREEN"


def test_without_a_build(client: TestClient) -> None:
    sid = save(client)["id"]
    listed = client.get("/api/screens")
    assert listed.status_code == 200 and listed.json()["build_id"] is None
    assert listed.json()["screens"][0]["last_run"] is None
    for method, url in [("POST", f"/api/screens/{sid}/runs"), ("GET", f"/api/screens/{sid}/diff")]:
        r = client.request(method, url)
        assert r.status_code == 503 and r.json()["error"] == "NO_BUILD"


# --- export and import ---------------------------------------------------------------------------


def test_export_then_import_round_trips(client: TestClient) -> None:
    save(client, "ROIC")
    save(client, "Cheap", {**ROIC, "limit": 25, "near_misses": False})
    exported = client.get("/api/screens/export").json()["export"]
    assert exported["format"] == "glint.saved-screens" and exported["version"] == 1
    assert [s["name"] for s in exported["screens"]] == ["ROIC", "Cheap"]

    r = client.post("/api/screens/import", json=exported)
    assert r.status_code == 201, r.text
    imported = r.json()["screens"]
    originals = client.get("/api/screens").json()["screens"][:2]
    assert {s["id"] for s in imported}.isdisjoint({s["id"] for s in originals})
    for new, old in zip(imported, originals, strict=True):
        assert (new["name"], new["screen"]) == (old["name"], old["screen"])
    # Exporting again gives the same screens twice over, byte for byte.
    again = client.get("/api/screens/export").json()["export"]["screens"]
    assert again == exported["screens"] + exported["screens"]


def test_import_is_all_or_nothing(client: TestClient) -> None:
    bad = {"format": "glint.saved-screens", "version": 1,
           "screens": [{"name": "ok", "screen": ROIC}, {"name": "", "screen": ROIC}]}  # fmt: skip
    assert client.post("/api/screens/import", json=bad).status_code == 422
    wrong = {"format": "something-else", "version": 1, "screens": []}
    assert client.post("/api/screens/import", json=wrong).status_code == 422
    assert client.get("/api/screens").json()["screens"] == []


# --- watchlists ----------------------------------------------------------------------------------


@pytest.mark.usefixtures("built")
def test_watchlist_routes(client: TestClient) -> None:
    ticker = client.post("/api/screen", json=ROIC).json()["results"][0]["ticker"]
    r = client.post("/api/watchlists", json={"name": "Watch"})
    assert r.status_code == 201
    wid = r.json()["watchlist"]["id"]
    added = client.post(
        f"/api/watchlists/{wid}/items", json={"ticker": ticker.lower(), "note": "n"}
    )
    assert added.status_code == 200, added.text
    assert [(i["ticker"], i["note"]) for i in added.json()["watchlist"]["items"]] == [(ticker, "n")]
    unknown = client.post(f"/api/watchlists/{wid}/items", json={"ticker": "NOPE1"})
    assert unknown.status_code == 404 and unknown.json()["error"] == "UNKNOWN_TICKER"

    noted = client.patch(f"/api/watchlists/{wid}/items/{ticker}", json={"note": "changed"})
    assert noted.json()["watchlist"]["items"][0]["note"] == "changed"
    renamed = client.patch(f"/api/watchlists/{wid}", json={"name": "Watch 2"})
    assert renamed.json()["watchlist"]["name"] == "Watch 2"
    assert [w["name"] for w in client.get("/api/watchlists").json()["watchlists"]] == ["Watch 2"]

    removed = client.delete(f"/api/watchlists/{wid}/items/{ticker}")
    assert removed.status_code == 200 and removed.json()["watchlist"]["items"] == []
    again = client.delete(f"/api/watchlists/{wid}/items/{ticker}")
    assert again.status_code == 404 and again.json()["error"] == "UNKNOWN_TICKER"

    assert client.delete(f"/api/watchlists/{wid}", params={"confirm": "Watch"}).status_code == 409
    assert client.delete(f"/api/watchlists/{wid}", params={"confirm": "Watch 2"}).status_code == 204
    gone = client.get(f"/api/watchlists/{wid}")
    assert gone.status_code == 404 and gone.json()["error"] == "UNKNOWN_WATCHLIST"


def test_adding_a_ticker_needs_a_build(client: TestClient) -> None:
    wid = client.post("/api/watchlists", json={"name": "W"}).json()["watchlist"]["id"]
    r = client.post(f"/api/watchlists/{wid}/items", json={"ticker": "AAPL"})
    assert r.status_code == 503 and r.json()["error"] == "NO_BUILD"


# --- owner scoping through the API ---------------------------------------------------------------


def test_another_owner_sees_nothing(client: TestClient, data: Path) -> None:
    sid = save(client)["id"]
    wid = client.post("/api/watchlists", json={"name": "W"}).json()["watchlist"]["id"]
    other = OwnerRow(id="other-owner", name="other", is_local=False, settings_json={},
                     created_at=datetime(2026, 12, 4, tzinfo=UTC))  # fmt: skip
    db = UserDatabase(data / "user.sqlite")
    with db.connect() as con:
        con.execute(
            "INSERT INTO owners (id, name, is_local, settings_json, created_at)"
            " VALUES ('other-owner', 'other', 0, '{}', '2026-12-04T00:00:00+00:00')"
        )
    client.app.dependency_overrides[current_owner] = lambda: other  # type: ignore[attr-defined]
    try:
        assert client.get("/api/screens").json()["screens"] == []
        assert client.get("/api/watchlists").json()["watchlists"] == []
        assert client.get(f"/api/screens/{sid}").status_code == 404
        assert client.delete(f"/api/screens/{sid}", params={"confirm": "ROIC"}).status_code == 404
        assert client.get(f"/api/watchlists/{wid}").status_code == 404
        assert client.get("/api/screens/export").json()["export"]["screens"] == []
    finally:
        client.app.dependency_overrides.clear()  # type: ignore[attr-defined]
    assert client.get(f"/api/screens/{sid}").status_code == 200


# --- review fixes --------------------------------------------------------------------------------


@pytest.mark.usefixtures("built")
def test_editing_the_filters_never_shows_the_old_filters_run(client: TestClient) -> None:
    sid = save(client)["id"]
    old = client.get("/api/screens").json()["screens"][0]["last_run"]
    stricter = {"filters": {"op": "and", "children": [
        {"metric": "roic", "cmp": "gte", "value": 0.30}]}}  # fmt: skip
    put = client.put(f"/api/screens/{sid}", json={"name": "ROIC", "screen": stricter}).json()
    assert put["last_run"] is None, "no run of the new filters yet"
    new = client.get("/api/screens").json()["screens"][0]["last_run"]
    engine_total = client.post("/api/screen", json={**stricter, "limit": 1000}).json()["total"]
    assert new["id"] == old["id"], "same build: the run is replaced in place"
    assert new["total"] == engine_total < old["total"]
    # Renaming doesn't change membership, so the run still counts as this screen's.
    renamed = client.patch(f"/api/screens/{sid}", json={"name": "Strict ROIC"}).json()
    assert renamed["last_run"]["total"] == engine_total


@pytest.mark.usefixtures("built")
def test_a_locked_user_database_is_503_not_500(
    client: TestClient, data: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    save(client)
    monkeypatch.setattr("glint.user.db.BUSY_TIMEOUT_MS", 50)

    holder = sqlite3.connect(data / "user.sqlite", isolation_level=None)
    holder.execute("BEGIN IMMEDIATE")  # another writer (the fund run) holds the write lock
    try:
        r = client.post("/api/screens", json={"name": "x", "screen": ROIC})
        assert r.status_code == 503 and r.json()["error"] == "USER_DB_UNAVAILABLE", r.text
    finally:
        holder.execute("ROLLBACK")
        holder.close()
    assert client.post("/api/screens", json={"name": "x", "screen": ROIC}).status_code == 201
