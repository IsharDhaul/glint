"""`web/mocks/nebula.json` is exactly what the export writes, in the contract's shapes."""

from pathlib import Path
from typing import Any

import orjson
import pytest

from glint.contracts.enums import ChatPlainReason
from glint.contracts.nebula import (
    ChatAnswer,
    ChatToolCall,
    ChatToolResult,
    ConversationResponse,
    NebulaOptionsResponse,
)
from glint.nebula import mock

COMMITTED = Path(__file__).resolve().parents[3] / "web" / "mocks" / mock.MOCK_FILE


@pytest.fixture(scope="module")
def exported(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:
    out = tmp_path_factory.mktemp("nebula-mock")
    mock.export_mocks(out)
    return orjson.loads((out / mock.MOCK_FILE).read_bytes())


def test_the_committed_mock_is_the_export_s(exported: dict[str, Any]) -> None:
    assert orjson.loads(COMMITTED.read_bytes()) == exported


def test_the_export_is_deterministic(exported: dict[str, Any], tmp_path: Path) -> None:
    mock.export_mocks(tmp_path)
    assert orjson.loads((tmp_path / mock.MOCK_FILE).read_bytes()) == exported


def test_the_mock_is_in_the_contract_s_shapes_and_says_it_is_illustrative(
    exported: dict[str, Any],
) -> None:
    assert exported["_about"].startswith("Illustrative (principle 13)")
    options = NebulaOptionsResponse.model_validate(exported["options"])
    assert options.model_available and options.default_model == "claude-sonnet-5-5"
    chats = [ConversationResponse.model_validate(c) for c in exported["conversations"]]
    assert [c.conversation.id for c in chats] == [*mock.CHAT_IDS, mock.PLAIN_ID]
    assert [c.conversation.title for c in chats] == [
        "What protects Adobe's margin?",
        "Find quality compounders and tell me who nearly made it",
        "Should I buy Adobe?",
    ]
    assert all(c.conversation.status.value == "idle" for c in chats)
    # An answered question with four steps, a screen, and a plain view that kept its steps.
    assert [i.kind.value for i in chats[0].items].count("tool_result") == 4
    assert chats[0].items[-1].answer is not None and chats[0].build_id == "20261211T091610Z"
    assert any(i.tool_call and i.tool_call.tool == "run_screen" for i in chats[1].items)
    assert chats[1].items[-1].answer is not None and chats[1].build_id == "synthetic"
    end = chats[2].items[-1]
    assert end.plain is not None and end.plain.reason is ChatPlainReason.RUN_BUDGET
    assert any(i.tool_result and i.tool_result.figures for i in chats[2].items)
    for chat in chats:
        assert [i.seq for i in chat.items] == list(range(1, len(chat.items) + 1))
        assert chat.items[-1].model == "claude-sonnet-5-5" and chat.items[-1].cost_usd is not None


def test_the_script_is_the_adobe_reply_and_every_plain_view(exported: dict[str, Any]) -> None:
    script = exported["script"]
    steps = [
        (ChatToolCall.model_validate(s["call"]), ChatToolResult.model_validate(s["result"]))
        for s in script["steps"]
    ]
    assert [c.tool for c, _ in steps] == [
        "find_company",
        "company_snapshot",
        "filing_text",
        "comps",
    ]
    assert all(c.call_id == r.call_id and r.ok for c, r in steps)
    answer = ChatAnswer.model_validate(script["answer"])
    printed = {f.id for _, r in steps for f in r.figures} | {
        e.id for _, r in steps for e in r.excerpts
    }
    assert answer.cites and set(answer.cites) <= printed
    assert script["build_id"] == "20261211T091610Z" and 0 < script["cost_usd"] < 0.10
    plains = script["plains"]
    assert set(plains) == {r.value for r in ChatPlainReason}
    for body in plains.values():
        assert 0 <= body["steps"] <= len(steps) and len(body["message"]) > 30
    assert plains["no_api_key"]["steps"] == 0 and plains["grounding_failed"]["steps"] == 4
    reasons = plains["grounding_failed"]["grounding"]["reasons"]
    assert any("invented number 41.0%" in r for r in reasons)
    assert any('verdict phrase "undervalued"' in r for r in reasons)
