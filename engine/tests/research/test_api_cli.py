# Starlette's TestClient is untyped without the optional httpx2 package.
# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false
"""`/api/research…` and `glint research` (WT-29 step 5) on the suite's synthetic build."""

import json
from pathlib import Path

import duckdb
import pytest
from fastapi.testclient import TestClient
from rich.console import Console
from typer.testing import CliRunner

from glint.api.app import create_app
from glint.api.build import BuildManager
from glint.api.routers import research as research_router
from glint.cli import app
from glint.contracts.enums import LlmMode
from glint.core.paths import Paths
from glint.jobs.runner import runner_for
from glint.llm.client import Gateway
from glint.llm.config import GatewayConfig
from glint.llm.gateway import recordings_dir
from glint.llm.transport import ReplayTransport
from glint.research import cli as research_cli
from glint.research.suite import SUITE, write_suite_build
from glint.user.db import UserDatabase
from tests.api.conftest import point_at
from tests.conftest import make_settings

BUILD = "syn-research"
TICKER = "SYN0001"


@pytest.fixture
def data(tmp_path: Path) -> Path:
    folder = tmp_path / "data"
    db = folder / "builds" / f"{BUILD}.duckdb"
    write_suite_build(db)
    with duckdb.connect(str(db)) as con:  # a second share class for the suite company
        con.execute(
            "UPDATE companies SET tickers = list_append(tickers, ?) WHERE primary_ticker = ?",
            [f"{TICKER}B", TICKER],
        )
    point_at(folder, BUILD)
    return folder


@pytest.fixture
def user_db(tmp_path: Path) -> UserDatabase:
    return UserDatabase(tmp_path / "user" / "user.sqlite")


@pytest.fixture
def client(
    data: Path, tmp_path: Path, user_db: UserDatabase, monkeypatch: pytest.MonkeyPatch
) -> TestClient:
    settings = make_settings(
        db_dir=data, raw_dir=tmp_path / "raw", llm_cache_dir=tmp_path / "llm-cache",
        llm_mode=LlmMode.REPLAY.value,
    )  # fmt: skip
    cfg = GatewayConfig.resolve(settings)

    def replay(db: UserDatabase) -> Gateway:
        return Gateway(cfg, ReplayTransport(recordings_dir(SUITE)), db)

    monkeypatch.setattr(research_router, "make_gateway", replay)
    manager = BuildManager(Paths(raw_dir=tmp_path / "raw", db_dir=data))
    return TestClient(create_app(manager, user_db=user_db))


def _make(client: TestClient, user_db: UserDatabase, body: dict[str, bool]) -> str:
    r = client.post(f"/api/research/{TICKER}", json=body)
    assert r.status_code == 202, r.text
    job = r.json()["job"]
    assert job["kind"] == "research_report"
    done = runner_for(user_db).wait(job["id"], timeout=60)
    assert done.status.value == "done", done.error
    assert done.ref_kind == "research_report" and done.ref_id
    return done.ref_id


def test_post_makes_a_full_report_and_get_returns_it(
    client: TestClient, user_db: UserDatabase
) -> None:
    assert client.get(f"/api/research/{TICKER}").json()["report"] is None
    report_id = _make(client, user_db, {})
    got = client.get(f"/api/research/reports/{report_id}")
    assert got.status_code == 200
    report = got.json()["report"]
    assert report["mode"] == "full" and report["ticker"] == TICKER
    assert all(s["text"] for s in report["sections"])
    claim_ids = {c["id"] for c in report["claims"]}
    assert all(set(s["claim_ids"]) <= claim_ids for s in report["sections"])
    latest = client.get(f"/api/research/{TICKER}").json()
    assert latest["report"]["id"] == report_id
    assert latest["build_id"] == report["build_id"] == BUILD


def test_post_no_llm_makes_the_plain_report(client: TestClient, user_db: UserDatabase) -> None:
    report = client.get(f"/api/research/reports/{_make(client, user_db, {'no_llm': True})}")
    body = report.json()["report"]
    assert body["mode"] == "plain" and "--no-llm" in body["plain_reason"]
    assert body["claims"], "the plain report carries every claim"


def test_any_share_class_finds_the_latest_report(
    data: Path, client: TestClient, user_db: UserDatabase
) -> None:
    report_id = _make(client, user_db, {"no_llm": True})
    second = client.get(f"/api/research/{TICKER}B").json()
    assert second["report"]["id"] == report_id


def test_unknown_ticker_and_report_are_404(client: TestClient) -> None:
    for url in ("/api/research/NOPE9", "/api/research/reports/nope"):
        r = client.get(url)
        assert r.status_code == 404
    assert client.get("/api/research/NOPE9").json()["error"] == "UNKNOWN_TICKER"
    assert client.post("/api/research/NOPE9", json={}).status_code == 404


runner = CliRunner()


@pytest.fixture
def cli_data(db_dir: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    write_suite_build(db_dir / "builds" / f"{BUILD}.duckdb")
    point_at(db_dir, BUILD)
    monkeypatch.setattr(research_cli, "console", Console(width=250))
    return db_dir


def test_cli_plain_report_says_why(cli_data: Path) -> None:
    result = runner.invoke(app, ["research", TICKER, "--no-llm"])
    assert result.exit_code == 0, result.output
    assert "No narrative:" in result.output and "--no-llm" in result.output
    assert "Revenue" in result.output and "$1.24B" in result.output
    assert "Educational tool. Not investment advice." in result.output
    assert (cli_data / "user.sqlite").exists(), "the report is stored in the user database"


def test_cli_json_is_the_stored_report(cli_data: Path) -> None:
    result = runner.invoke(app, ["research", TICKER, "--no-llm", "--json"])
    assert result.exit_code == 0, result.output
    body = json.loads(result.output[result.output.index("{") :])
    assert body["mode"] == "plain" and body["claims"]


def test_cli_unknown_ticker_exits_1(cli_data: Path) -> None:
    result = runner.invoke(app, ["research", "NOPE9", "--no-llm"])
    assert result.exit_code == 1
