# Starlette's TestClient is untyped without the optional httpx2 package.
# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from glint.api.app import create_app
from glint.api.errors import PRESET_BODY_HINT
from tests.api.test_plan_stubs import PLAN_STUBS

MVP_REQUESTS: list[tuple[str, str, dict[str, object] | None]] = [
    ("GET", "/api/metrics", None),
    ("GET", "/api/sectors", None),
    ("POST", "/api/screen", {}),
    ("POST", "/api/screen/export", {}),
    ("GET", "/api/distribution?metric=roic", None),
    ("GET", "/api/search?q=appel", None),
    ("GET", "/api/companies/AAPL", None),
    ("GET", "/api/companies/AAPL/history?metric=roic", None),
    ("GET", "/api/snapshot/meta", None),
    ("GET", "/api/snapshot/values", None),
    ("GET", "/api/prices/SPY?from=2026-01-02", None),  # PLAN.md §4.7, built in WT-20
]
"""§5.5 MVP routes that need a build: 503 NO_BUILD without one."""

USER_REQUESTS: list[tuple[str, str, dict[str, object] | None]] = [
    ("GET", "/api/screens", None),
    ("POST", "/api/screens", {"name": "x", "screen": {}}),
    ("GET", "/api/screens/export", None),
    ("POST", "/api/screens/import", {"screens": [{"name": "x", "screen": {}}]}),
    ("GET", "/api/screens/s1", None),
    ("PUT", "/api/screens/s1", {"name": "x", "screen": {}}),
    ("PATCH", "/api/screens/s1", {"name": "y"}),
    ("DELETE", "/api/screens/s1?confirm=x", None),
    ("POST", "/api/screens/s1/duplicate", None),
    ("GET", "/api/screens/s1/runs", None),
    ("POST", "/api/screens/s1/runs", None),
    ("GET", "/api/screens/s1/diff", None),
    ("GET", "/api/watchlists", None),
    ("POST", "/api/watchlists", {"name": "x"}),
    ("GET", "/api/watchlists/w1", None),
    ("PATCH", "/api/watchlists/w1", {"name": "y"}),
    ("DELETE", "/api/watchlists/w1?confirm=x", None),
    ("POST", "/api/watchlists/w1/items", {"ticker": "AAPL"}),
    ("PATCH", "/api/watchlists/w1/items/AAPL", {"note": "watch margins"}),
    ("DELETE", "/api/watchlists/w1/items/AAPL", None),
]
"""v1 (WT-12) routes: user.sqlite data, built in WT-12 (tests/api/test_saved.py covers each)."""

STUB_REQUESTS: list[tuple[str, str, dict[str, object] | None]] = [
    ("POST", "/api/nl-screen", {"prompt": "profitable small caps"}),
]
"""v2 (WT-13) routes: 501 until their worktree lands. Every §5.5 MVP route is
implemented (WT-08)."""

BUILDLESS_REQUESTS: list[tuple[str, str, dict[str, object] | None]] = [
    ("GET", "/api/health", None),
    ("GET", "/api/meta", None),
    ("GET", "/api/presets", None),
    ("GET", "/api/presets/magic-formula", None),
    ("GET", "/api/me", None),  # WT-12: user.sqlite only, no build needed
    ("GET", "/api/me/settings", None),
    ("GET", "/api/me/layout", None),
]
"""Routes that answer 200 with or without a build."""


@pytest.fixture
def bare_client(db_dir: Path) -> TestClient:
    """No build: GLINT_DB_DIR points at an empty temp dir."""
    return TestClient(create_app())


def test_health(bare_client: TestClient) -> None:
    r = bare_client.get("/api/health")
    assert r.status_code == 200
    assert r.json() == {"build_id": None, "status": "ok"}


def test_meta_without_build(bare_client: TestClient) -> None:
    r = bare_client.get("/api/meta")
    assert r.status_code == 200
    body = r.json()
    assert body["build_id"] is None
    assert body["synthetic"] is False
    assert "No build yet" in body["warnings"][0]
    assert body["universe_rules"]["stale_annual_report_months"] > 0  # config, even with no build


@pytest.mark.parametrize(("method", "url", "body"), MVP_REQUESTS)
def test_mvp_routes_without_build_are_503(
    bare_client: TestClient, method: str, url: str, body: dict[str, object] | None
) -> None:
    r = bare_client.request(method, url, json=body)
    assert r.status_code == 503, r.text
    assert r.json()["error"] == "NO_BUILD"


@pytest.mark.parametrize(("method", "url", "body"), BUILDLESS_REQUESTS)
def test_buildless_routes_are_200(
    bare_client: TestClient, method: str, url: str, body: dict[str, object] | None
) -> None:
    assert bare_client.request(method, url, json=body).status_code == 200


@pytest.mark.parametrize(("method", "url", "body"), STUB_REQUESTS)
def test_stub_routes_return_501_error_model(
    bare_client: TestClient, method: str, url: str, body: dict[str, object] | None
) -> None:
    r = bare_client.request(method, url, json=body)
    assert r.status_code == 501, r.text
    assert r.json() == {
        "build_id": None,
        "error": "NOT_IMPLEMENTED",
        "message": r.json()["message"],
        "path": None,
    }
    assert "WT-" in r.json()["message"]


@pytest.mark.parametrize(("method", "url", "body"), USER_REQUESTS)
def test_user_routes_without_a_build_answer_in_the_error_model(
    bare_client: TestClient, method: str, url: str, body: dict[str, object] | None
) -> None:
    """No 501 and no 500: each WT-12 route works without a build or says why it can't."""
    r = bare_client.request(method, url, json=body)
    assert r.status_code not in {500, 501}, r.text
    if r.status_code >= 400:
        assert set(r.json()) == {"build_id", "error", "message", "path"}, r.text


@pytest.mark.parametrize("url", ["/api/screens/s1", "/api/watchlists/w1"])
def test_deleting_a_screen_or_watchlist_needs_confirm(bare_client: TestClient, url: str) -> None:
    """Never delete a user's data without a confirmation in the API contract (WT-12)."""
    r = bare_client.delete(url)
    assert r.status_code == 422, r.text
    assert r.json()["path"] == ["query", "confirm"]
    assert r.json()["error"] == "INVALID_REQUEST"


def test_saved_screen_body_errors_are_invalid_request_not_preset_hint(
    bare_client: TestClient,
) -> None:
    """Only /api/screen and /api/screen/export take a Screen body; /api/screens is WT-12's."""
    r = bare_client.post("/api/screens", json={"name": "", "screen": {}})
    assert r.status_code == 422, r.text
    assert r.json()["error"] == "INVALID_REQUEST"
    assert r.json()["message"] != PRESET_BODY_HINT


def test_a_whole_preset_posted_to_screen_gets_the_hint(client: TestClient) -> None:
    r = client.post("/api/screen", json={"id": "magic-formula", "screen": {"limit": 5000}})
    assert r.status_code == 422, r.text
    assert r.json()["error"] == "INVALID_SCREEN"
    assert r.json()["message"] == PRESET_BODY_HINT


def test_every_openapi_path_is_covered() -> None:
    paths = set(create_app().openapi()["paths"])
    covered = {
        url.split("?")[0]
        .replace("magic-formula", "{preset_id}")
        .replace("/AAPL/history", "/{ticker}/history")
        .replace("/companies/AAPL", "/companies/{ticker}")
        .replace("/prices/SPY", "/prices/{ticker}")
        .replace("/screens/s1", "/screens/{screen_id}")
        .replace("/watchlists/w1/items/AAPL", "/watchlists/{watchlist_id}/items/{ticker}")
        .replace("/watchlists/w1", "/watchlists/{watchlist_id}")
        for _, url, _ in MVP_REQUESTS + USER_REQUESTS + STUB_REQUESTS + BUILDLESS_REQUESTS
    }
    covered |= {path for _, path, *_ in PLAN_STUBS}  # PLAN.md §4.7 stubs (WT-18)
    covered |= {"/api/fund/mandate"}  # WT-22: tests/fund/test_limits_mandate.py
    covered |= {  # WT-26: tests/fund/test_api_cli.py, tests/fund/test_mock.py
        "/api/fund",
        "/api/fund/init",
        "/api/fund/positions",
        "/api/fund/nav",
        "/api/fund/ledger",
        "/api/filings/{ticker}/text",
    }
    covered |= {"/api/valuation/config"}  # WT-53 contract: tests/valuation/test_api_cli.py
    # WT-55 contract: tests/metrics/test_explain_api.py (real fixtures), test_companies.py
    covered |= {"/api/companies/{ticker}/metrics/{metric}/explain"}
    # contract-next-review: tests/agents/test_api.py, tests/agents/test_next_review.py
    covered |= {"/api/fund/reviews/next"}
    assert paths == covered


def test_invalid_screen_is_422_with_path(client: TestClient) -> None:
    r = client.post("/api/screen", json={"limit": 5000})
    assert r.status_code == 422
    body = r.json()
    assert body["error"] == "INVALID_SCREEN"
    assert body["path"] == ["limit"]


def test_bad_query_is_invalid_request(client: TestClient) -> None:
    r = client.get("/api/search")
    assert r.status_code == 422
    assert r.json()["error"] == "INVALID_REQUEST"


def test_schema_mismatch_is_503(bare_client: TestClient, db_dir: Path) -> None:
    db_dir.mkdir(parents=True)
    (db_dir / "current.json").write_text(
        '{"build_id": "b0", "path": "builds/b0.duckdb", "db_schema_version": 999,'
        ' "synthetic": false, "created_at": "2026-10-28T00:00:00Z"}'
    )
    r = bare_client.get("/api/meta")
    assert r.status_code == 503
    assert r.json()["error"] == "SCHEMA_MISMATCH"
    assert r.json()["build_id"] == "b0"


def test_nested_invalid_condition_path_has_no_union_tags(client: TestClient) -> None:
    body = {
        "filters": {
            "op": "and",
            "children": [
                {"op": "or", "children": [{"metric": "roic", "cmp": "between", "value": [2, 1]}]}
            ],
        }
    }
    r = client.post("/api/screen", json=body)
    assert r.status_code == 422
    assert r.json()["path"] == ["filters", "children", 0, "children", 0]


@pytest.mark.parametrize(
    ("method", "url", "status", "code"),
    [("GET", "/api/nope", 404, "NOT_FOUND"), ("POST", "/api/health", 405, "METHOD_NOT_ALLOWED")],
)
def test_framework_errors_use_error_model(
    bare_client: TestClient, method: str, url: str, status: int, code: str
) -> None:
    r = bare_client.request(method, url)
    assert r.status_code == status
    assert r.json()["error"] == code
    assert "build_id" in r.json()


def test_corrupt_pointer_is_no_build(bare_client: TestClient, db_dir: Path) -> None:
    db_dir.mkdir(parents=True)
    (db_dir / "current.json").write_text("{not json")
    r = bare_client.get("/api/meta")
    assert r.status_code == 503
    assert r.json()["error"] == "NO_BUILD"
    assert bare_client.get("/api/health").status_code == 200
