"""The client: request shape, replay, schema checks, retry and the plain view."""

import json
from collections.abc import Mapping
from pathlib import Path

import pytest

from glint.contracts.enums import LlmSurface, ModelRole
from glint.llm.client import Completion, Gateway, PlainReason, build_request
from glint.llm.config import GatewayConfig
from glint.llm.transport import MissingRecordingError, ModelCallError, RawResponse, Request
from glint.user.db import UserDatabase
from tests.llm.conftest import PROMPT, PURPOSE, Note, Planter

INPUTS = {"company": "Example Corp", "revenue": "$1.24B"}
GOOD = json.dumps({"note": "Revenue was $1.24B.", "conviction": 0.5})


def ask(gateway: Gateway, inputs: Mapping[str, object] = INPUTS) -> Completion[Note]:
    return gateway.complete(
        purpose=PURPOSE,
        prompt=PROMPT,
        inputs=inputs,
        schema=Note,
        model_role=ModelRole.REASONING,
        surface=LlmSurface.FUND,
    )


def test_request_is_deterministic_and_caches_the_stable_prefix() -> None:
    def req(inputs: dict[str, int], context: dict[str, str] | None = None) -> Request:
        return build_request(
            model="m", prompt=PROMPT, inputs=inputs, context=context, schema=Note, max_tokens=10
        )

    a = req({"b": 1, "a": 2})
    b = req({"a": 2, "b": 1})
    assert a == b
    # No context: the breakpoint sits on the system prompt.
    assert a["system"][-1]["cache_control"] == {"type": "ephemeral"}
    assert "cache_control" not in a["messages"][0]["content"][-1]
    assert a["output_config"]["format"]["type"] == "json_schema"
    assert a["output_config"]["format"]["schema"]["additionalProperties"] is False

    # With context: the breakpoint closes the context block; the varying inputs come after it.
    c = req({"q": 1}, {"digest": "x"})
    first, last = c["messages"][0]["content"]
    assert first["cache_control"] == {"type": "ephemeral"} and "<context>" in first["text"]
    assert "cache_control" not in last and "<inputs>" in last["text"]
    assert "cache_control" not in c["system"][-1]
    for forbidden in ("temperature", "top_p", "top_k", "thinking"):
        assert forbidden not in c


def test_replay_answers_from_a_recording(gateway: Gateway, plant: Planter) -> None:
    plant(GOOD, inputs=INPUTS)
    result = ask(gateway)
    assert result.ok and result.answer == Note(note="Revenue was $1.24B.", conviction=0.5)
    assert result.grounding is not None and result.grounding.attempts == 1
    assert result.prompt_version == "1"


def test_a_missing_recording_fails(gateway: Gateway) -> None:
    with pytest.raises(MissingRecordingError, match="glint llm record"):
        ask(gateway)


def test_schema_failure_retries_once_then_plain_view(gateway: Gateway, plant: Planter) -> None:
    bad = '{"note": "no conviction"}'
    plant(bad, inputs=INPUTS)
    why = "the answer doesn't match the schema at conviction: Field required"
    plant(bad, inputs=INPUTS, retry_of=(bad, f"- {why}"))
    result = ask(gateway)
    assert result.answer is None and result.plain_reason is PlainReason.GROUNDING_FAILED
    assert result.grounding is not None
    assert result.grounding.attempts == 2 and result.grounding.fallback
    assert result.grounding.reasons == [why, why]
    assert result.usage.input_tokens == 2_000  # both attempts are paid for


def test_retry_that_succeeds_is_grounded(gateway: Gateway, plant: Planter) -> None:
    plant("not json", inputs=INPUTS, stop_reason="max_tokens")
    plant(GOOD, inputs=INPUTS, retry_of=("not json", "- the answer was cut off at max_tokens"))
    result = ask(gateway)
    assert result.ok and result.grounding is not None and result.grounding.attempts == 2


def test_refusal_is_the_plain_view_without_retry(gateway: Gateway, plant: Planter) -> None:
    plant("", inputs=INPUTS, stop_reason="refusal")
    result = ask(gateway)
    assert result.plain_reason is PlainReason.REFUSAL


def test_no_key_is_the_plain_view(cfg: GatewayConfig, user_db: UserDatabase) -> None:
    result = ask(Gateway(cfg, None, user_db))
    assert result.plain_reason is PlainReason.NO_API_KEY and result.call_id is None


def test_api_error_is_the_plain_view(cfg: GatewayConfig, user_db: UserDatabase) -> None:
    class Failing:
        def send(self, request: Request) -> RawResponse:
            raise ModelCallError("API 529: overloaded")

    result = ask(Gateway(cfg, Failing(), user_db))
    assert result.plain_reason is PlainReason.MODEL_ERROR


def test_unknown_purpose_has_no_max_tokens(gateway: Gateway) -> None:
    with pytest.raises(ValueError, match="no max_tokens"):
        gateway.complete(
            purpose="nope",
            prompt=PROMPT,
            inputs={},
            schema=Note,
            model_role=ModelRole.REASONING,
            surface=LlmSurface.FUND,
        )


def test_recordings_are_keyed_by_the_request(plant: Planter, recordings: Path) -> None:
    a = plant(GOOD, inputs={"x": 1})
    b = plant(GOOD, inputs={"x": 2})
    assert a != b and a.parent == b.parent == recordings
    saved = json.loads(a.read_text())
    assert saved["note"] == "planted by a test" and saved["request"]["max_tokens"] == 400
