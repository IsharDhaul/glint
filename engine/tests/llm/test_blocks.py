"""A chat response keeps every content block: live, recorded and replayed (WT-70 step 2)."""

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx2
import pytest

from glint.llm.transport import (
    AnthropicTransport,
    BlockResponse,
    ChatTransport,
    FillMissingTransport,
    MissingRecordingError,
    ModelCallError,
    ModelCallUncertainError,
    RawResponse,
    RecordingTransport,
    ReplayTransport,
    Request,
    Usage,
    recording_path,
    write_recording,
)

REQUEST: Request = {
    "model": "claude-sonnet-5-5",
    "max_tokens": 100,
    "system": [{"type": "text", "text": "s"}],
    "messages": [{"role": "user", "content": [{"type": "text", "text": "q"}]}],
    "tools": [{"name": "t", "description": "d", "input_schema": {"type": "object"}}],
    "output_config": {"effort": "medium"},
}
# Blocks as the API sends them: a thinking block with no text and a signature, a text block with
# its null citations, and a tool call with the caller the API adds.
BLOCKS: list[dict[str, Any]] = [
    {"type": "thinking", "thinking": "", "signature": "sig-abc"},
    {"type": "text", "text": "Looking it up.", "citations": None},
    {
        "type": "tool_use",
        "id": "toolu_01",
        "name": "t",
        "input": {"ticker": "EXMP"},
        "caller": {"type": "direct"},
    },
]
USAGE = Usage(12, 34, cache_read_tokens=900, cache_write_tokens=100)
RESPONSE = BlockResponse("claude-sonnet-5-5", BLOCKS, "tool_use", USAGE)


def api_body(**changes: Any) -> dict[str, Any]:
    return {
        "id": "msg_01",
        "type": "message",
        "role": "assistant",
        "model": "claude-sonnet-5-5",
        "content": BLOCKS,
        "stop_reason": "tool_use",
        "stop_sequence": None,
        "stop_details": None,
        "usage": {
            "input_tokens": 12,
            "output_tokens": 34,
            "cache_read_input_tokens": 900,
            "cache_creation_input_tokens": 100,
            "cache_creation": {"ephemeral_5m_input_tokens": 100, "ephemeral_1h_input_tokens": 0},
        },
        **changes,
    }


class FakeChatApi:
    def __init__(self) -> None:
        self.requests: list[Request] = []

    def send(self, request: Request) -> RawResponse:
        raise AssertionError("a chat round goes through send_blocks")

    def send_blocks(self, request: Request) -> BlockResponse:
        self.requests.append(request)
        return RESPONSE


Handler = Callable[[httpx2.Request], httpx2.Response]


def answers(status: int, body: dict[str, Any]) -> Handler:
    return lambda request: httpx2.Response(status, json=body)


def live(handler: Handler, naps: list[float] | None = None) -> AnthropicTransport:
    """The live transport over a mock HTTP layer: the SDK runs, no socket opens, no real sleep."""
    client = httpx2.Client(transport=httpx2.MockTransport(handler))
    waited = naps if naps is not None else []
    return AnthropicTransport("sk-test", http_client=client, sleep=waited.append)


def test_blocks_survive_json_unchanged() -> None:
    again = BlockResponse.from_json(json.loads(json.dumps(RESPONSE.to_json())))
    assert again == RESPONSE
    assert again.blocks[0] == {"type": "thinking", "thinking": "", "signature": "sig-abc"}
    assert again.text == "Looking it up."


def test_a_recorded_round_replays_with_every_block(tmp_path: Path) -> None:
    api = FakeChatApi()
    assert RecordingTransport(api, tmp_path).send_blocks(REQUEST) == RESPONSE
    stored = json.loads(recording_path(tmp_path, REQUEST).read_text())
    assert stored["note"] == "recorded live" and stored["request"] == REQUEST
    assert (
        stored["response"]["blocks"] == BLOCKS and stored["response"]["stop_reason"] == "tool_use"
    )
    assert stored["response"]["usage"]["cache_read_tokens"] == 900

    replay = ReplayTransport(tmp_path)
    assert isinstance(replay, ChatTransport)
    assert replay.send_blocks(REQUEST) == RESPONSE
    with pytest.raises(MissingRecordingError, match="glint llm record"):
        replay.send_blocks({**REQUEST, "max_tokens": 101})


def test_fill_missing_replays_a_recorded_round_and_sends_the_rest(tmp_path: Path) -> None:
    write_recording(tmp_path, REQUEST, RESPONSE, note="planted by a test")
    api = FakeChatApi()
    fill = FillMissingTransport(api, tmp_path)
    assert fill.send_blocks(REQUEST) == RESPONSE and api.requests == []
    other = {**REQUEST, "max_tokens": 101}
    assert fill.send_blocks(other) == RESPONSE and api.requests == [other] and fill.sent == 1
    assert recording_path(tmp_path, other).exists()


def test_the_live_path_sends_the_body_as_built_and_keeps_the_blocks_as_returned() -> None:
    seen: list[Any] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(json.loads(request.content))
        return httpx2.Response(200, json=api_body())

    got = live(handler).send_blocks(REQUEST)
    assert seen == [REQUEST]  # nothing added, nothing dropped (no `stream`, no `thinking`)
    assert got == RESPONSE  # blocks are the API's own JSON, null citations and caller included


def test_the_live_path_reports_a_refusals_category_and_the_one_hour_writes() -> None:
    body = api_body(
        content=[],
        stop_reason="refusal",
        stop_details={"type": "refusal", "category": "cyber", "explanation": None},
        usage={
            "input_tokens": 5,
            "output_tokens": 0,
            "cache_read_input_tokens": 0,
            "cache_creation_input_tokens": 40,
            "cache_creation": {"ephemeral_5m_input_tokens": 0, "ephemeral_1h_input_tokens": 40},
        },
    )
    got = live(answers(200, body)).send_blocks(REQUEST)
    assert got.stop_reason == "refusal" and got.refusal_category == "cyber" and got.blocks == []
    assert got.usage == Usage(5, 0, 0, 40, 40)


def test_the_live_path_tells_a_refused_request_from_one_lost_in_transit() -> None:
    error = {"type": "error", "error": {"type": "invalid_request_error", "message": "bad tool"}}
    naps: list[float] = []
    with pytest.raises(ModelCallError, match="API 400") as refused:
        live(answers(400, error), naps).send_blocks(REQUEST)
    assert not isinstance(refused.value, ModelCallUncertainError)  # a 400 isn't billed
    assert naps == []  # and asking again would get the same answer

    tries: list[httpx2.Request] = []

    def dropped(request: httpx2.Request) -> httpx2.Response:
        tries.append(request)
        raise httpx2.ReadTimeout("timed out", request=request)

    with pytest.raises(ModelCallUncertainError, match="connection"):
        live(dropped, naps).send_blocks(REQUEST)
    # It may have been answered, and billed: it is never sent a second time, or a second answer
    # would be metered as the only one.
    assert len(tries) == 1 and naps == []


def test_the_live_path_tries_again_only_after_a_status_that_means_not_run() -> None:
    overloaded = {"type": "error", "error": {"type": "overloaded_error", "message": "busy"}}
    statuses = [529, 429, 200]
    naps: list[float] = []

    def flaky(request: httpx2.Request) -> httpx2.Response:
        status = statuses.pop(0)
        return httpx2.Response(status, json=api_body() if status == 200 else overloaded)

    assert live(flaky, naps).send_blocks(REQUEST) == RESPONSE
    assert statuses == [] and naps == [1.0, 2.0]

    naps.clear()
    with pytest.raises(ModelCallError, match="API 529"):
        live(answers(529, overloaded), naps).send_blocks(REQUEST)
    assert naps == [1.0, 2.0]  # three tries in all, then the plain reason
