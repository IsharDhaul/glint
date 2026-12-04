"""Every PLAN.md §4.7 endpoint answers 501 naming the worktree that builds it (WT-18)."""

# Starlette's TestClient is untyped without the optional httpx2 package.
# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from glint.api.app import create_app

_MANDATE: dict[str, object] = {
    "single_name_max": 0.15,
    "sector_max": 0.35,
    "cash_floor": 0.05,
    "order_max_adv_fraction": 0.01,
    "daily_turnover_max": 0.2,
    "allow_shorts": False,
    "stale_price_max_sessions": 3,
    "drawdown_brake": -0.15,
    "slippage_bps": 5,
    "commission_per_order": 0,
}
_DCF: dict[str, object] = {
    "assumptions": {"growth": 0.08, "discount_rate": 0.09, "terminal_growth": 0.03}
}

PLAN_STUBS: list[tuple[str, str, str, dict[str, object] | None, str]] = [
    # (method, OpenAPI path, request URL, body, worktree)
    ("GET", "/api/me", "/api/me", None, "WT-12"),
    ("GET", "/api/me/settings", "/api/me/settings", None, "WT-12"),
    ("PUT", "/api/me/settings", "/api/me/settings", {"theme": "assay"}, "WT-12"),
    ("GET", "/api/me/layout", "/api/me/layout", None, "WT-12"),
    ("PUT", "/api/me/layout", "/api/me/layout", {"panels": []}, "WT-12"),
    ("GET", "/api/usage", "/api/usage", None, "WT-21"),
    ("GET", "/api/jobs/{job_id}", "/api/jobs/j1", None, "WT-21"),
    ("GET", "/api/valuation/{ticker}/comps", "/api/valuation/ADBE/comps", None, "WT-25"),
    ("POST", "/api/valuation/{ticker}/dcf", "/api/valuation/ADBE/dcf", _DCF, "WT-25"),
    ("GET", "/api/research/{ticker}", "/api/research/ADBE", None, "WT-29"),
    ("POST", "/api/research/{ticker}", "/api/research/ADBE", {"no_llm": True}, "WT-29"),
    ("GET", "/api/research/reports/{report_id}", "/api/research/reports/r1", None, "WT-29"),
    ("GET", "/api/calls", "/api/calls", None, "WT-28"),
    ("GET", "/api/calls/{call_id}", "/api/calls/fict-03-2026q3", None, "WT-28"),
    ("GET", "/api/calls/{call_id}/stress", "/api/calls/fict-03-2026q3/stress", None, "WT-28"),
    ("POST", "/api/pitches", "/api/pitches", {"report_id": "r1", "direction": "long"}, "WT-32"),
    ("GET", "/api/pitches/{pitch_id}", "/api/pitches/p1", None, "WT-32"),
    ("GET", "/api/pitches/{pitch_id}/deck.pptx", "/api/pitches/p1/deck.pptx", None, "WT-32"),
    ("GET", "/api/fund", "/api/fund", None, "WT-26"),
    ("POST", "/api/fund/init", "/api/fund/init", {"name": "Glint Paper Fund"}, "WT-26"),
    ("GET", "/api/fund/positions", "/api/fund/positions", None, "WT-26"),
    ("GET", "/api/fund/nav", "/api/fund/nav", None, "WT-26"),
    ("GET", "/api/fund/ledger", "/api/fund/ledger?tail=20", None, "WT-26"),
    ("GET", "/api/fund/mandate", "/api/fund/mandate", None, "WT-22"),
    ("PUT", "/api/fund/mandate", "/api/fund/mandate", _MANDATE, "WT-22"),
    ("POST", "/api/room/proposals", "/api/room/proposals", {"ticker": "ADBE"}, "WT-33"),
    ("GET", "/api/room/debates", "/api/room/debates", None, "WT-33"),
    ("GET", "/api/room/debates/{debate_id}", "/api/room/debates/d1", None, "WT-33"),
    ("GET", "/api/room/debates/{debate_id}/events", "/api/room/debates/d1/events", None, "WT-33"),
    ("POST", "/api/room/decisions/{debate_id}", "/api/room/decisions/d1", {"outcome": "approve"},
     "WT-33"),
    ("PUT", "/api/room/mode", "/api/room/mode", {"mode": "human"}, "WT-35"),
]  # fmt: skip

# Endpoints whose worktree has landed: still listed above (OpenAPI coverage in test_app.py reads
# PLAN_STUBS), no longer 501. Each worktree adds its own rows here when it fills a stub.
BUILT: set[tuple[str, str]] = {
    ("GET", "/api/jobs/{job_id}"),  # WT-21
    ("GET", "/api/usage"),  # WT-21
}
STILL_STUBBED = [s for s in PLAN_STUBS if (s[0], s[1]) not in BUILT]


@pytest.fixture
def bare_client(db_dir: Path) -> TestClient:
    return TestClient(create_app())


@pytest.mark.parametrize("stub", STILL_STUBBED, ids=lambda s: f"{s[0]} {s[1]}")
def test_plan_endpoint_is_501_naming_its_worktree(
    bare_client: TestClient, stub: tuple[str, str, str, dict[str, object] | None, str]
) -> None:
    method, _, url, body, worktree = stub
    r = bare_client.request(method, url, json=body)
    assert r.status_code == 501, r.text
    assert r.json() == {
        "build_id": None,
        "error": "NOT_IMPLEMENTED",
        "message": f"Not implemented yet ({worktree})",
        "path": None,
    }


def test_every_plan_endpoint_is_in_openapi() -> None:
    spec = create_app().openapi()["paths"]
    for method, path, *_ in PLAN_STUBS:
        assert method.lower() in spec.get(path, {}), f"{method} {path}"
