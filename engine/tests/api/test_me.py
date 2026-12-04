"""`/api/me`, `/api/me/settings`, `/api/me/layout` (WT-12) on a temp user.sqlite."""

# Starlette's TestClient is untyped without the optional httpx2 package.
# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false
from contextlib import closing
from datetime import datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from glint.api.app import create_app
from glint.api.build import BuildManager
from glint.core.paths import Paths
from glint.user.db import UserDatabase


@pytest.fixture
def user_db(tmp_path: Path) -> UserDatabase:
    return UserDatabase(tmp_path / "data" / "user.sqlite")


@pytest.fixture
def client(tmp_path: Path, user_db: UserDatabase) -> TestClient:
    """No build at all: /api/me works without one."""
    manager = BuildManager(Paths(raw_dir=tmp_path / "raw", db_dir=tmp_path / "data"))
    return TestClient(create_app(manager, user_db=user_db))


def test_me_is_the_local_owner(client: TestClient, user_db: UserDatabase) -> None:
    r = client.get("/api/me")
    assert r.status_code == 200, r.text
    body = r.json()
    owner = user_db.ensure()
    assert body["build_id"] is None
    served = body["owner"]
    assert (served["id"], served["name"], served["is_local"]) == (owner.id, "local", True)
    assert datetime.fromisoformat(served["created_at"]) == owner.created_at


def test_settings_default_to_night_and_persist(client: TestClient, user_db: UserDatabase) -> None:
    assert client.get("/api/me/settings").json()["settings"] == {"theme": "night"}
    r = client.put("/api/me/settings", json={"theme": "assay"})
    assert r.status_code == 200 and r.json()["settings"] == {"theme": "assay"}
    assert client.get("/api/me/settings").json()["settings"] == {"theme": "assay"}
    with closing(user_db.connect()) as con:
        stored = con.execute("SELECT settings_json FROM owners WHERE is_local = 1").fetchone()[0]
    assert stored == '{"theme":"assay"}'


def test_unknown_stored_keys_are_kept_but_not_served(
    client: TestClient, user_db: UserDatabase
) -> None:
    owner = user_db.ensure()
    with closing(user_db.connect()) as con:
        con.execute(
            'UPDATE owners SET settings_json = \'{"theme": "assay", "later": 1}\' WHERE id = ?',
            (owner.id,),
        )
    assert client.get("/api/me/settings").json()["settings"] == {"theme": "assay"}
    client.put("/api/me/settings", json={"theme": "night"})
    with closing(user_db.connect()) as con:
        stored = con.execute(
            "SELECT settings_json FROM owners WHERE id = ?", (owner.id,)
        ).fetchone()
    assert stored[0] == '{"later":1,"theme":"night"}'


def test_bad_theme_is_422(client: TestClient) -> None:
    r = client.put("/api/me/settings", json={"theme": "neon"})
    assert r.status_code == 422 and r.json()["error"] == "INVALID_REQUEST"


def test_layout_round_trips(client: TestClient) -> None:
    assert client.get("/api/me/layout").json()["layout"] is None
    layout = {
        "page": "dashboard",
        "panels": [
            {"id": "nav", "x": 0, "y": 0, "w": 8, "h": 4},
            {"id": "watchlist", "x": 8, "y": 0, "w": 4, "h": 4},
        ],
    }
    r = client.put("/api/me/layout", json=layout)
    assert r.status_code == 200 and r.json()["layout"] == layout
    assert client.get("/api/me/layout").json()["layout"] == layout
    assert client.get("/api/me/layout?page=fund").json()["layout"] is None
    moved = {**layout, "panels": layout["panels"][:1]}
    client.put("/api/me/layout", json=moved)
    assert client.get("/api/me/layout").json()["layout"] == moved


@pytest.mark.parametrize(
    ("panels", "path"),
    [
        ([{"id": "nav", "x": 6, "y": 0, "w": 8, "h": 4}], ["body", "panels", 0, "w"]),
        (
            [
                {"id": "nav", "x": 0, "y": 0, "w": 4, "h": 4},
                {"id": "nav", "x": 4, "y": 0, "w": 4, "h": 4},
            ],
            ["body", "panels", 1, "id"],
        ),
    ],
)
def test_layout_off_grid_or_duplicate_is_422(
    client: TestClient, panels: list[dict[str, object]], path: list[object]
) -> None:
    r = client.put("/api/me/layout", json={"panels": panels})
    assert r.status_code == 422, r.text
    assert r.json()["error"] == "INVALID_REQUEST" and r.json()["path"] == path
    assert client.get("/api/me/layout").json()["layout"] is None
