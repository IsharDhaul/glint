"""The `gateway_converse` suite (WT-70 step 7): a recorded conversation with two tools, replayed
with no network, and `glint llm record` running it against a stand-in API."""

import json
from contextlib import closing
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from glint.cli import app
from glint.contracts.config import load_llm
from glint.contracts.enums import ChatEffort, LlmMode, LlmSurface
from glint.llm import cli as llm_cli
from glint.llm.client import Gateway
from glint.llm.config import GatewayConfig
from glint.llm.gateway import open_gateway, recordings_dir
from glint.llm.grounding import GroundingRules, check
from glint.llm.metering import read_calls
from glint.llm.suites import (
    CONVERSE_MODEL,
    CONVERSE_QUESTION,
    CONVERSE_RESULTS,
    ConverseAnswer,
    converse_suite,
    converse_tool_result,
    resolve_suite,
)
from glint.llm.transport import (
    BlockResponse,
    RawResponse,
    RecordingTransport,
    ReplayTransport,
    Request,
    Usage,
)
from glint.user.db import UserDatabase
from tests.llm.conftest import gateway_config

runner = CliRunner()
FOLDER = recordings_dir("gateway_converse")


def use(tool_id: str, name: str, tool_input: dict[str, str]) -> dict[str, Any]:
    return {"type": "tool_use", "id": tool_id, "name": name, "input": tool_input}


class ScriptedApi:
    """Stands in for the API: a company lookup, then the metric, then the answer."""

    SCRIPT: tuple[tuple[list[dict[str, Any]], str], ...] = (
        ([use("toolu_1", "company_snapshot", {"ticker": "EXMP"})], "tool_use"),
        (
            [use("toolu_2", "metric_history", {"company_id": "c-0042", "metric": "roic"})],
            "tool_use",
        ),
        (
            [{"type": "text", "text": '{"answer": "It rose to 15.2%.", "figures": ["15.2%"]}'}],
            "end_turn",
        ),
    )

    def __init__(self) -> None:
        self.requests: list[Request] = []

    def send(self, request: Request) -> RawResponse:
        raise AssertionError("a chat round goes through send_blocks")

    def send_blocks(self, request: Request) -> BlockResponse:
        blocks, stop = self.SCRIPT[len(self.requests)]
        self.requests.append(request)
        return BlockResponse(
            request["model"], blocks, stop, Usage(900, 60, 700 * len(self.requests))
        )


def test_the_recorded_conversation_replays_with_no_network(tmp_path: Path) -> None:
    """Three rounds recorded once from the API (`glint llm record gateway_converse`): the model
    finds the company, reads the metric with the id the first tool returned, then answers."""
    db = UserDatabase(tmp_path / "user.sqlite")
    gateway = open_gateway(suite="gateway_converse", cfg=gateway_config(tmp_path), user_db=db)
    assert isinstance(gateway.transport, ReplayTransport)

    rounds = converse_suite(gateway, "replay-1")

    assert [r.stop_reason for r in rounds] == ["tool_use", "tool_use", "end_turn"]
    assert all(r.ok and r.model == CONVERSE_MODEL and r.effort is ChatEffort.MEDIUM for r in rounds)
    called = [[(u["name"], u["input"]) for u in r.tool_uses] for r in rounds]
    assert called == [
        [("company_snapshot", {"ticker": "EXMP"})],
        [("metric_history", {"company_id": "c-0042", "metric": "roic"})],
        [],
    ]
    # The answer comes back in the schema's shape, with the tool's figures as the tool printed them.
    answer = ConverseAnswer.model_validate_json(rounds[2].text)
    for figure in ("11.8%", "13.9%", "15.2%"):
        assert figure in answer.answer and figure in answer.figures

    # Grounding walks it as it walks every other answer: checked against the person's words and
    # every tool result, under the research surface's rules, nothing is invented.
    results = [
        converse_tool_result({"id": "t", "name": name})["content"] for name in CONVERSE_RESULTS
    ]
    source = "\n".join([CONVERSE_QUESTION, *results])
    rules = GroundingRules(LlmSurface.RESEARCH, tuple(load_llm().verdict_phrases), None)
    assert check(answer, source, rules) == []

    # Caching: the first round writes the tools and system prefix; each later round reads what
    # the one before it wrote, so a long chat reads its history from the cache.
    assert rounds[0].usage.cache_write_tokens > 0
    assert rounds[1].usage.cache_read_tokens > 0
    assert rounds[2].usage.cache_read_tokens > rounds[1].usage.cache_read_tokens

    # One priced row per round, under one run.
    with closing(db.connect()) as con:
        calls = read_calls(con, db.ensure().id)
    assert [c.id for c in calls] == [r.call_id for r in rounds]
    assert {(c.purpose, c.run_id, c.ref_kind, c.ref_id, c.model) for c in calls} == {
        ("nebula_chat", "replay-1", "suite", "gateway_converse", CONVERSE_MODEL)
    }
    assert sum(c.cost_usd for c in calls) == pytest.approx(sum(r.cost_usd for r in rounds))
    assert all(c.cost_usd > 0 for c in calls)


def test_the_recordings_are_live_ones_and_each_round_sent_the_one_before_it_back_unchanged() -> (
    None
):
    stored = [json.loads(p.read_text()) for p in sorted(FOLDER.glob("*.json"))]
    assert len(stored) == 3 and {s["note"] for s in stored} == {"recorded live"}
    by_length = sorted(stored, key=lambda s: len(s["request"]["messages"]))
    assert [len(s["request"]["messages"]) for s in by_length] == [1, 3, 5]
    first, second, third = by_length
    # What round one returned is round two's assistant turn, block for block (thinking included).
    assert second["request"]["messages"][1]["content"] == first["response"]["blocks"]
    assert third["request"]["messages"][3]["content"] == second["response"]["blocks"]
    assert third["request"]["messages"][1]["content"] == first["response"]["blocks"]
    # The system prompt and the tools never change within the conversation.
    assert first["request"]["system"] == second["request"]["system"] == third["request"]["system"]
    assert first["request"]["tools"] == second["request"]["tools"] == third["request"]["tools"]


def test_the_suite_stops_when_the_model_answers_and_resolves_by_name() -> None:
    name, suite = resolve_suite("gateway_converse")
    assert name == "gateway_converse" and suite is converse_suite
    assert "fictional" in CONVERSE_RESULTS["company_snapshot"]["name"]
    assert "EXMP" in CONVERSE_QUESTION
    unknown = converse_tool_result({"id": "toolu_9", "name": "delete_everything", "input": {}})
    assert unknown["is_error"] is True and unknown["tool_use_id"] == "toolu_9"


def test_record_command_runs_the_conversation_and_writes_one_recording_a_round(
    tmp_path: Path, db_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    monkeypatch.setenv("GLINT_LLM_CACHE_DIR", str(tmp_path / "cache"))
    folder = tmp_path / "fixtures" / "gateway_converse"
    api = ScriptedApi()

    def fake_open(
        _settings: object, *, suite: str, cfg: GatewayConfig, missing_only: bool
    ) -> Gateway:
        assert cfg.mode is LlmMode.RECORD and suite == "gateway_converse" and not missing_only
        return Gateway(cfg, RecordingTransport(api, folder), UserDatabase(db_dir / "user.sqlite"))

    def fake_dir(_name: str) -> Path:
        return folder

    monkeypatch.setattr(llm_cli, "open_gateway", fake_open)
    monkeypatch.setattr(llm_cli, "recordings_dir", fake_dir)

    result = runner.invoke(app, ["llm", "record", "gateway_converse", "--yes"])

    assert result.exit_code == 0, result.output
    assert len(api.requests) == 3 and len(list(folder.glob("*.json"))) == 3
    # Each round sent the conversation so far: the question, then a turn and its tool result more.
    assert [len(r["messages"]) for r in api.requests] == [1, 3, 5]
    assert api.requests[2]["messages"][4]["content"][0]["tool_use_id"] == "toolu_2"
    assert "called company_snapshot (medium effort; 700 prompt tokens read" in result.output
    assert "called metric_history" in result.output and "answered" in result.output
    assert "3 calls" in result.output and "3 recordings" in result.output
