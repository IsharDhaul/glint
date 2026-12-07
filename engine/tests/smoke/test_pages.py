# Starlette's TestClient is untyped without the optional httpx2 package.
# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false
"""`glint smoke`'s page checks (WT-52 step 6) on the research suite's synthetic build: each passes
on an empty user database and on stored work, and names the defect it exists to catch."""

import copy
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from glint.agents import mock as room_mock
from glint.api.app import create_app
from glint.api.build import BuildManager
from glint.calls import corpus as corpus_io
from glint.calls.classifier import classified_dir, save_classification
from glint.calls.generator import generate
from glint.core.paths import Paths
from glint.jobs.runner import runner_for
from glint.research.suite import write_suite_build
from glint.smoke.checks import (
    check_calls,
    check_fund,
    check_pages,
    check_pitches,
    check_research,
    check_room,
    load_expectations,
)
from glint.user.db import UserDatabase
from tests.api.conftest import point_at
from tests.calls.test_classified_read import saved

BUILD = "syn-pages"
TICKER = "SYN0001"
SEED = 7


@pytest.fixture(scope="module")
def data(tmp_path_factory: pytest.TempPathFactory) -> Path:
    folder = tmp_path_factory.mktemp("pages") / "data"
    write_suite_build(folder / "builds" / f"{BUILD}.duckdb")
    point_at(folder, BUILD)
    return folder


def _raw(tmp_path: Path, *, corpus: bool = True, labels: bool = True) -> Path:
    raw = tmp_path / "raw"
    if corpus:
        c = generate(SEED)
        folder = raw / "calls" / "fictional"
        corpus_io.write(c, folder)
        if labels:
            for call_id in c.calls:
                save_classification(classified_dir(folder), saved(c, call_id))
    return raw


def _client(data: Path, tmp_path: Path, **raw: bool) -> tuple[TestClient, UserDatabase]:
    user_db = UserDatabase(tmp_path / "user" / "user.sqlite")
    manager = BuildManager(Paths(raw_dir=_raw(tmp_path, **raw), db_dir=data))
    return TestClient(create_app(manager, user_db=user_db)), user_db


@pytest.fixture
def client(data: Path, tmp_path: Path) -> TestClient:
    return _client(data, tmp_path)[0]


class _Body:
    def __init__(self, status_code: int, body: Any) -> None:
        self.status_code, self.body = status_code, body

    def json(self) -> Any:
        return self.body


class Tampered:
    """The real API with one path's body edited (or served from `canned`)."""

    def __init__(
        self,
        client: TestClient | None,
        edits: dict[str, Callable[[Any], None]] | None = None,
        canned: dict[str, Any] | None = None,
    ) -> None:
        self.client, self.edits, self.canned = client, edits or {}, canned or {}

    def get(self, url: str, *, params: Any = None) -> Any:
        if url in self.canned:
            return _Body(200, copy.deepcopy(self.canned[url]))
        assert self.client is not None, url
        resp = self.client.get(url, params=params)
        for path, edit in self.edits.items():
            if url == path:
                body = copy.deepcopy(resp.json())
                edit(body)
                return _Body(resp.status_code, body)
        return resp

    def post(self, url: str, *, json: Any = None) -> Any:
        raise AssertionError(f"smoke never posts to a page route: {url}")


def _stored_work(client: TestClient, user_db: UserDatabase) -> str:
    """A plain report, a long pitch from it and a started fund, through the API."""
    r = client.post(f"/api/research/{TICKER}", json={"no_llm": True})
    assert r.status_code == 202, r.text
    done = runner_for(user_db).wait(r.json()["job"]["id"], timeout=60)
    assert done.status.value == "done", done.error
    p = client.post("/api/pitches", json={"report_id": done.ref_id, "direction": "long"})
    assert p.status_code == 200, p.text
    f = client.post("/api/fund/init", json={"name": "Smoke fund"})
    assert f.status_code == 200, f.text
    return p.json()["pitch"]["id"]


# --- an empty user database ----------------------------------------------------------------------


def test_an_empty_user_database_passes_and_says_so(client: TestClient) -> None:
    checks = check_pages(client, [TICKER])
    assert all(c.ok for c in checks), [(c.name, c.problems) for c in checks]
    detail = {c.name: c.detail for c in checks}
    assert detail[f"research {TICKER}"].startswith("no report yet")
    assert detail["pitches"] == "0 pitches"
    assert detail["fund"].startswith("no fund yet")
    assert detail["agent room"] == "0 debates"
    assert detail["calls"].startswith("96 fictional calls from 12 companies")


def test_expectations_name_the_research_tickers() -> None:
    assert load_expectations().research  # the real-build run checks stored reports


# --- calls ---------------------------------------------------------------------------------------


def test_no_corpus_fails_and_says_how_to_make_it(data: Path, tmp_path: Path) -> None:
    client, _ = _client(data, tmp_path, corpus=False)
    c = check_calls(client)
    assert c.problems == ["no fictional calls: run `glint calls synth`"]


def test_a_corpus_without_labels_fails_and_says_how_to_label_it(data: Path, tmp_path: Path) -> None:
    client, _ = _client(data, tmp_path, labels=False)
    c = check_calls(client)
    assert len(c.problems) == 1 and "run `glint calls eval`" in c.problems[0]


# --- stored work ---------------------------------------------------------------------------------


def test_stored_work_passes(data: Path, tmp_path: Path) -> None:
    client, user_db = _client(data, tmp_path)
    _stored_work(client, user_db)
    checks = check_pages(client, [TICKER])
    assert all(c.ok for c in checks), [(c.name, c.problems) for c in checks]
    detail = {c.name: c.detail for c in checks}
    assert detail[f"research {TICKER}"].startswith("plain report")
    assert detail["pitches"] == "1 pitches, newest 1 read"
    assert detail["fund"].startswith("Smoke fund · 0 positions · 1 sessions")
    assert detail["fund"].endswith("chain verified")


def test_research_defects_fail(data: Path, tmp_path: Path) -> None:
    client, user_db = _client(data, tmp_path)
    _stored_work(client, user_db)
    path = f"/api/research/{TICKER}"

    def dangle(b: Any) -> None:
        b["report"]["sections"][0]["claim_ids"].append("nope")

    def other_build(b: Any) -> None:
        b["report"]["claims"][0]["build_id"] = "another"

    def unlisted(b: Any) -> None:
        b["report"]["accessions"] = []

    def no_reason(b: Any) -> None:
        b["report"]["plain_reason"] = None

    for edit, words in [
        (dangle, "section claim ids don't resolve"),
        (other_build, "claims from another build"),
        (unlisted, "cite filings the report doesn't list"),
        (no_reason, "plain report without a reason"),
    ]:
        c = check_research(Tampered(client, {path: edit}), TICKER)
        assert any(words in p for p in c.problems), (words, c.problems)


def test_a_pitch_figure_not_in_its_report_fails(data: Path, tmp_path: Path) -> None:
    client, user_db = _client(data, tmp_path)
    pitch_id = _stored_work(client, user_db)

    def plant(b: Any) -> None:
        b["pitch"]["sections"][0]["claim_ids"].append("invented")

    c = check_pitches(Tampered(client, {f"/api/pitches/{pitch_id}": plant}))
    assert len(c.problems) == 1 and "1 figures aren't in its report" in c.problems[0]


def test_a_broken_ledger_chain_fails(data: Path, tmp_path: Path) -> None:
    client, user_db = _client(data, tmp_path)
    _stored_work(client, user_db)

    def unverify(b: Any) -> None:
        b["chain_verified"] = False

    c = check_fund(Tampered(client, {"/api/fund/ledger": unverify}))
    assert c.problems == ["the ledger's hash chain doesn't verify"]


# --- the agent room (a recorded debate, served as the API serves it) ----------------------------


@pytest.fixture(scope="module")
def recorded(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:
    """The room mock's debate: made by the engine from the agent suite's recordings."""
    return room_mock.responses(tmp_path_factory.mktemp("room"))  # type: ignore[return-value]


def _room(recorded: dict[str, Any], edit: Callable[[Any], None] | None = None) -> Tampered:
    canned: dict[str, Any] = {"/api/room/debates": recorded["debates"]}
    for debate_id, body in recorded["debate"].items():
        b = copy.deepcopy(body)
        if edit:
            edit(b)
        canned[f"/api/room/debates/{debate_id}"] = b
    return Tampered(None, canned=canned)


def test_a_recorded_debate_passes(recorded: dict[str, Any]) -> None:
    c = check_room(_room(recorded))
    assert c.ok, c.problems
    assert c.detail == "1 debates, newest 1 read"


def test_a_shown_turn_that_failed_grounding_fails(recorded: dict[str, Any]) -> None:
    def ungrounded(b: Any) -> None:
        turn = next(t for t in b["debate"]["turns"] if t["output"] is not None)
        turn["grounded"] = False

    c = check_room(_room(recorded, ungrounded))
    assert len(c.problems) == 1 and "shown but not grounded" in c.problems[0]
