"""Modes: replay is the test default (anything else is refused under pytest), record saves what
replay reads, and `glint llm record` runs a suite end to end (against a fake API here)."""

import json
from dataclasses import replace
from pathlib import Path

import pytest
from typer.testing import CliRunner

from glint.cli import app
from glint.contracts.enums import LlmMode
from glint.llm import cli as llm_cli
from glint.llm.client import Gateway
from glint.llm.config import GatewayConfig
from glint.llm.gateway import make_transport, open_gateway, recordings_dir
from glint.llm.suites import GATEWAY_INPUTS, resolve_suite
from glint.llm.transport import (
    FillMissingTransport,
    LlmError,
    RawResponse,
    RecordingTransport,
    ReplayTransport,
    Request,
    Usage,
    recording_path,
    write_recording,
)
from glint.user.db import UserDatabase
from tests.conftest import make_settings
from tests.llm.conftest import gateway_config

runner = CliRunner()


class FakeApi:
    """Stands in for the Anthropic API: answers every request with the same text."""

    def __init__(self, text: str) -> None:
        self.text = text
        self.requests: list[Request] = []

    def send(self, request: Request) -> RawResponse:
        self.requests.append(request)
        return RawResponse(request["model"], self.text, "end_turn", Usage(900, 60, 0, 700))


GOOD_NOTE = json.dumps({"note": "Revenue was $1.24B and ROIC was 15.2%.", "conviction": 0.9})


def test_under_pytest_only_replay_opens(tmp_path: Path) -> None:
    for mode in (LlmMode.LIVE, LlmMode.RECORD):
        cfg = replace(gateway_config(tmp_path, mode=mode), api_key="sk-test")
        with pytest.raises(LlmError, match="tests replay recordings"):
            make_transport(cfg, "gateway")


def test_replay_needs_a_suite(tmp_path: Path) -> None:
    with pytest.raises(LlmError, match="needs a suite"):
        make_transport(gateway_config(tmp_path), None)
    t = make_transport(gateway_config(tmp_path), "gateway")
    assert isinstance(t, ReplayTransport) and t.folder == recordings_dir("gateway")


def test_suite_names_cannot_escape_the_recordings_folder() -> None:
    with pytest.raises(LlmError):
        recordings_dir("../../etc")


def test_open_gateway_in_replay(tmp_path: Path) -> None:
    cfg = gateway_config(tmp_path)
    db = UserDatabase(tmp_path / "u.sqlite")
    g = open_gateway(suite="gateway", cfg=cfg, user_db=db)
    assert isinstance(g.transport, ReplayTransport) and g.cache is not None
    assert g.cache.folder == cfg.cache_dir


def test_recorded_answers_replay_exactly(tmp_path: Path) -> None:
    folder = tmp_path / "suite"
    api = FakeApi(GOOD_NOTE)
    request: Request = {"model": "m", "max_tokens": 5, "system": [], "messages": []}
    recorded = RecordingTransport(api, folder).send(request)
    replayed = ReplayTransport(folder).send(request)
    assert replayed == recorded
    [file] = folder.glob("*.json")
    assert json.loads(file.read_text())["note"] == "recorded live"


def test_the_gateway_suite_uses_illustrative_formatted_figures() -> None:
    assert "fictional" in GATEWAY_INPUTS["company"]
    assert GATEWAY_INPUTS["figures"]["revenue_ttm"] == "$1.24B"
    assert GATEWAY_INPUTS["figures"]["net_debt"] == "−$3.40B"


def test_suites_resolve_by_name_or_path() -> None:
    assert resolve_suite("gateway")[0] == "gateway"
    folder, fn = resolve_suite("glint.llm.suites:gateway_suite")
    assert folder == "llm_suites_gateway_suite" and callable(fn)
    with pytest.raises(LlmError, match="no suite"):
        resolve_suite("nope")


def test_record_command_runs_the_suite_and_writes_recordings(
    tmp_path: Path, db_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    monkeypatch.setenv("GLINT_LLM_CACHE_DIR", str(tmp_path / "cache"))
    folder = tmp_path / "fixtures" / "gateway"
    api = FakeApi(GOOD_NOTE)

    def fake_open(
        _settings: object, *, suite: str, cfg: GatewayConfig, missing_only: bool
    ) -> Gateway:
        assert cfg.mode is LlmMode.RECORD and suite == "gateway" and not missing_only
        db = UserDatabase(db_dir / "user.sqlite")
        return Gateway(cfg, RecordingTransport(api, folder), db)

    monkeypatch.setattr(llm_cli, "open_gateway", fake_open)

    def fake_dir(_name: str) -> Path:
        return folder

    monkeypatch.setattr(llm_cli, "recordings_dir", fake_dir)

    result = runner.invoke(app, ["llm", "record", "gateway", "--yes"])

    assert result.exit_code == 0, result.output
    assert len(api.requests) == 2  # one per model role
    assert {r["model"] for r in api.requests} == {"claude-sonnet-5-5", "claude-haiku-5-5"}
    assert len(list(folder.glob("*.json"))) == 2
    assert "2 calls" in result.output and "2 recordings" in result.output
    assert "grounded" in result.output


def test_record_command_needs_a_key(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    no_key = make_settings(db_dir=tmp_path / "data", llm_cache_dir=tmp_path / "cache")
    monkeypatch.setattr(llm_cli, "get_settings", lambda: no_key)
    result = runner.invoke(app, ["llm", "record", "gateway", "--yes"])
    assert result.exit_code == 2 and "needs ANTHROPIC_API_KEY" in result.output


def test_fill_missing_replays_what_is_recorded_and_sends_only_the_rest(tmp_path: Path) -> None:
    # WT-68: re-recording one turn of a suite must not pay for, or move, the others.
    folder = tmp_path / "rec"
    api = FakeApi(GOOD_NOTE)
    old = {"model": "claude-sonnet-5-5", "messages": [{"role": "user", "content": "a"}]}
    new = {"model": "claude-opus-5-5", "messages": [{"role": "user", "content": "a"}]}
    kept = RawResponse(model="claude-sonnet-5-5", text="kept", stop_reason="end_turn",
                       usage=Usage(1, 1))  # fmt: skip
    write_recording(folder, old, kept, note="planted by a test")
    t = FillMissingTransport(api, folder)
    assert t.send(old).text == "kept"
    t.send(new)
    assert t.sent == 1 and [r["model"] for r in api.requests] == ["claude-opus-5-5"]
    assert recording_path(folder, new).exists()
