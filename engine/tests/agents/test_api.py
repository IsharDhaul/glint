# Starlette's TestClient is untyped without the optional httpx2 package.
# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false
"""`/api/room…` (WT-33 step 5) on the suite's synthetic build, with planted answers. Never real
data."""

import json
import time
from contextlib import closing
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from glint.agents import inputs as ins
from glint.api.app import create_app
from glint.api.build import BuildManager
from glint.api.routers import room as room_router
from glint.contracts.enums import AgentRole, LlmMode
from glint.core.paths import Paths
from glint.fund.clock import ReplayClock
from glint.fund.prices import PriceBook
from glint.jobs.runner import runner_for
from glint.llm.client import Gateway
from glint.llm.config import GatewayConfig
from glint.research.store import get_digest, latest_report
from glint.research.suite import write_suite_build
from glint.user.db import UserDatabase
from tests.agents.conftest import ScriptedTransport, analyst_answer, pm_answer, risk_answer
from tests.api.conftest import point_at
from tests.conftest import make_settings

BUILD = "syn-room"
TICKER = "SYN0001"


@pytest.fixture
def data(tmp_path: Path) -> Path:
    folder = tmp_path / "data"
    write_suite_build(folder / "builds" / f"{BUILD}.duckdb")
    point_at(folder, BUILD)
    return folder


@pytest.fixture
def user_db(tmp_path: Path) -> UserDatabase:
    return UserDatabase(tmp_path / "user" / "user.sqlite")


@pytest.fixture
def transport() -> ScriptedTransport:
    return ScriptedTransport()


@pytest.fixture
def client(
    data: Path,
    tmp_path: Path,
    user_db: UserDatabase,
    transport: ScriptedTransport,
    monkeypatch: pytest.MonkeyPatch,
) -> TestClient:
    settings = make_settings(
        db_dir=data, raw_dir=tmp_path / "raw", llm_cache_dir=tmp_path / "llm-cache",
        llm_mode=LlmMode.REPLAY.value,
    )  # fmt: skip
    cfg = GatewayConfig.resolve(settings)

    def gateway(db: UserDatabase) -> Gateway:
        return Gateway(cfg, transport, db)

    def clock(p: PriceBook) -> ReplayClock:
        return ReplayClock(p.calendar, p.calendar[-1])

    monkeypatch.setattr(room_router, "make_gateway", gateway)
    monkeypatch.setattr(room_router, "make_clock", clock)
    manager = BuildManager(Paths(raw_dir=tmp_path / "raw", db_dir=data))
    return TestClient(create_app(manager, user_db=user_db))


def _report(client: TestClient, user_db: UserDatabase, ticker: str = TICKER) -> None:
    r = client.post(f"/api/research/{ticker}", json={"no_llm": True})
    assert r.status_code == 202, r.text
    done = runner_for(user_db).wait(r.json()["job"]["id"], timeout=60)
    assert done.status.value == "done", done.error


def claim_for(user_db: UserDatabase, cik: str) -> str:
    owner = user_db.ensure().id
    with closing(user_db.connect()) as con:
        report = latest_report(con, owner, cik)
        assert report is not None
        digest = get_digest(con, owner, report.id)
    assert digest is not None
    keys = ins.claims_view(digest)
    return "metric.roic" if "metric.roic" in keys else next(iter(keys))


def plant(transport: ScriptedTransport, claim: str, ticker: str = TICKER) -> None:
    transport.say(AgentRole.ANALYST, analyst_answer(ticker, claim, size=0.30))
    transport.say(AgentRole.RISK, risk_answer(0.06))
    transport.say(AgentRole.ANALYST, analyst_answer(ticker, claim, size=0.06))
    transport.say(AgentRole.PM, pm_answer("approve", 0.06))


def _wait(client: TestClient, debate_id: str) -> dict[str, Any]:
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        body = client.get(f"/api/room/debates/{debate_id}").json()["debate"]
        if body["status"] != "running":
            return body
        time.sleep(0.05)
    raise AssertionError("the debate didn't finish")


def _events(text: str) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for block in text.strip().split("\n\n"):
        lines = dict(line.split(": ", 1) for line in block.splitlines())
        out.append({"event": lines["event"], **json.loads(lines["data"])})
    return out


def test_propose_stream_and_decide(
    client: TestClient, user_db: UserDatabase, transport: ScriptedTransport
) -> None:
    assert client.post("/api/fund/init", json={"name": "Test fund"}).status_code == 200
    _report(client, user_db)
    cik = client.get(f"/api/companies/{TICKER}").json()["company"]["cik"]
    plant(transport, claim_for(user_db, cik))

    r = client.post("/api/room/proposals", json={"ticker": TICKER})
    assert r.status_code == 202, r.text
    started = r.json()["debate"]
    assert started["status"] == "running" and started["proposal"]["size"] == 0.0
    debate = _wait(client, started["id"])
    assert debate["status"] == "awaiting_decision"
    assert [t["agent"] for t in debate["turns"]] == ["analyst", "risk", "analyst", "pm"]
    assert debate["order"] is None  # null until decided
    assert debate["report_build_id"] == BUILD  # the report's build, which the agents read

    # One event per finished turn and check, in order, then the status; the stream ends here
    # only because the test reads it after the debate (awaiting a decision isn't final).
    decision = client.post(f"/api/room/decisions/{started['id']}", json={"outcome": "approve",
                                                                          "size": 0.5})  # fmt: skip
    assert decision.status_code == 422
    assert decision.json()["error"] == "INVALID_REQUEST"
    ok = client.post(f"/api/room/decisions/{started['id']}", json={"outcome": "approve"})
    assert ok.status_code == 200, ok.text
    decided = ok.json()["debate"]
    assert decided["status"] == "decided"
    assert decided["decision"]["size"] == pytest.approx(0.06)
    assert decided["checks"][-1]["stage"] == "decision"
    # The order the broker placed, and the session it set for the fill (beyond the build's last
    # session here, so the broker's next weekday), read back from the order row.
    with closing(user_db.connect()) as con:
        row = con.execute("SELECT id, session FROM orders").fetchone()
    assert decided["order"] == {"id": row["id"], "fill_session": row["session"]}
    assert client.get(f"/api/room/debates/{started['id']}").json()["debate"] == decided

    stream = client.get(f"/api/room/debates/{started['id']}/events")
    assert stream.status_code == 200
    assert stream.headers["content-type"].startswith("text/event-stream")
    events = _events(stream.text)
    kinds = [e["event"] for e in events]
    assert kinds == ["turn", "check", "turn", "turn", "check", "turn", "check", "decision",
                     "status"]  # fmt: skip
    assert events[-1]["status"] == "decided"
    assert all(e["turn"]["grounded"] for e in events if e["event"] == "turn")

    listed = client.get("/api/room/debates").json()["debates"]
    assert [d["id"] for d in listed] == [started["id"]]


def test_no_action_through_the_api(
    client: TestClient, user_db: UserDatabase, transport: ScriptedTransport
) -> None:
    """A proposal below the threshold: the debate ends as `no_action`, the turn carries the typed
    decision fields, the stream ends, and there is nothing to decide (WT-64)."""
    assert client.post("/api/fund/init", json={"name": "Test fund"}).status_code == 200
    _report(client, user_db)
    cik = client.get(f"/api/companies/{TICKER}").json()["company"]["cik"]
    transport.say(
        AgentRole.ANALYST, analyst_answer(TICKER, claim_for(user_db, cik), size=0.1, p_thesis=0.4)
    )
    r = client.post("/api/room/proposals", json={"ticker": TICKER})
    assert r.status_code == 202, r.text
    debate = _wait(client, r.json()["debate"]["id"])
    assert debate["status"] == "no_action" and debate["decision"] is None
    assert debate["checks"] == []
    [turn] = debate["turns"]
    assert turn["grounded"] is True and turn["output"]["action"] == "buy"  # the model's answer
    assert (turn["p_thesis"], turn["upside"], turn["downside"]) == (0.4, 0.3, -0.2)
    assert turn["kill_criteria"] == [
        {"kind": "exit_trigger", "trigger": "stop_loss:-0.15", "condition": None},
        {"kind": "filing_condition", "trigger": None,
         "condition": "Free cash flow turns negative."},
    ]  # fmt: skip
    assert turn["key_unknowns"][0]["resolved_by"] == "The next annual report."
    na = turn["no_action"]
    assert (na["reason"], na["forced"], na["min_p_thesis"]) == ("LOW_PROBABILITY", True, 0.55)

    stream = client.get(f"/api/room/debates/{debate['id']}/events")
    events = _events(stream.text)
    assert [e["event"] for e in events] == ["turn", "status"]
    assert events[-1]["status"] == "no_action"
    assert events[0]["turn"]["no_action"]["forced"] is True

    refused = client.post(f"/api/room/decisions/{debate['id']}", json={"outcome": "approve"})
    assert refused.status_code == 422 and "no_action" in refused.json()["message"]
    listed = client.get("/api/room/debates").json()["debates"]
    assert [(d["id"], d["status"]) for d in listed] == [(debate["id"], "no_action")]
    led = client.get("/api/fund/ledger?tail=1").json()["events"]
    assert led[0]["event_type"] == "no_action" and led[0]["payload"]["reason"] == "LOW_PROBABILITY"


def test_errors(client: TestClient, user_db: UserDatabase) -> None:
    r = client.post("/api/room/proposals", json={"ticker": TICKER})
    assert r.status_code == 404 and "fund" in r.json()["message"]
    client.post("/api/fund/init", json={"name": "Test fund"})
    r = client.post("/api/room/proposals", json={"ticker": TICKER})
    assert r.status_code == 422 and "report" in r.json()["message"]
    r = client.post("/api/room/proposals", json={"ticker": "NOPE"})
    assert r.status_code == 404 and r.json()["error"] == "UNKNOWN_TICKER"
    assert client.get("/api/room/debates/missing").status_code == 404
    assert client.get("/api/room/debates/missing/events").status_code == 404
    r = client.post("/api/room/decisions/missing", json={"outcome": "reject"})
    assert r.status_code == 404


def test_next_reviews_404_without_a_fund_then_one_row_per_holding(
    client: TestClient, data: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    paths = Paths(raw_dir=tmp_path / "raw", db_dir=data)
    monkeypatch.setattr(room_router, "review_paths", lambda: paths)
    r = client.get("/api/fund/reviews/next")
    assert r.status_code == 404, r.text
    assert client.post("/api/fund/init", json={"name": "Test fund"}).status_code == 200
    r = client.get("/api/fund/reviews/next")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["build_id"] == BUILD and body["reviews"] == []  # nothing held yet
    assert body["session"] == body["processed_through"]  # init processes its first session
