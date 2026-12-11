"""`Gateway.converse`: one round of a conversation with tools (WT-70).

The request it builds, the checks before sending, the caps and the one `llm_calls` row a round
writes. Rounds are planted recordings; nothing reaches a network.
"""

from collections.abc import Mapping, Sequence
from contextlib import closing
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from pydantic import BaseModel, create_model
from typer.testing import CliRunner

from glint.cli import app
from glint.contracts.enums import ChatEffort, LlmSurface, ModelRole
from glint.contracts.user import LlmCallRow
from glint.llm.budget import (
    actual_cost,
    cache_ttls,
    estimate_cost,
    estimate_input_tokens,
    month_to_date,
)
from glint.llm.chat import (
    CHAT_PURPOSE,
    ChatRequestError,
    Round,
    ToolSpec,
    build_chat_request,
    schema_load,
    stop_outcome,
    without_thinking,
)
from glint.llm.client import Gateway, PlainReason, build_request
from glint.llm.config import GatewayConfig
from glint.llm.metering import read_calls, record_call
from glint.llm.transport import (
    BlockResponse,
    LlmError,
    ModelCallError,
    ModelCallUncertainError,
    RawResponse,
    ReplayTransport,
    Request,
    Usage,
    canonical,
)
from glint.user.db import UserDatabase, new_id
from tests.llm.conftest import (
    CHAT_PROMPT,
    HAIKU,
    NOW,
    PROMPT,
    SONNET,
    TOOLS,
    Answer,
    Note,
    RoundPlanter,
    gateway_config,
    plant_chat_round,
)

runner = CliRunner()

QUESTION: list[dict[str, Any]] = [{"role": "user", "content": "How has EXMP's ROIC moved?"}]
# A round as the API returns it: thinking with no text and a signature, then a tool call.
CALL: list[dict[str, Any]] = [
    {"type": "thinking", "thinking": "", "signature": "sig-1"},
    {
        "type": "tool_use",
        "id": "toolu_1",
        "name": "company_snapshot",
        "input": {"ticker": "EXMP"},
        "caller": {"type": "direct"},
    },
]
RESULT: dict[str, Any] = {
    "role": "user",
    "content": [{"type": "tool_result", "tool_use_id": "toolu_1", "content": '{"roic": "15.2%"}'}],
}
ANSWER: list[dict[str, Any]] = [
    {"type": "thinking", "thinking": "", "signature": "sig-2"},
    {"type": "text", "text": '{"answer": "ROIC was 15.2%."}', "citations": None},
]
SECOND: list[dict[str, Any]] = [*QUESTION, {"role": "assistant", "content": CALL}, RESULT]


def say(
    gateway: Gateway,
    messages: Sequence[Mapping[str, Any]] = QUESTION,
    *,
    model: str = SONNET,
    effort: ChatEffort | str = ChatEffort.MEDIUM,
    run_id: str | None = None,
    ref_id: str | None = None,
) -> Round:
    """One round. With no `run_id` it is a reply of its own, as a first round is."""
    return gateway.converse(
        prompt=CHAT_PROMPT,
        messages=messages,
        tools=TOOLS,
        schema=Answer,
        model=model,
        effort=effort,
        run_id=run_id or f"reply-{new_id()}",
        ref_id=ref_id,
    )


def build(messages: Sequence[Mapping[str, Any]] = QUESTION, **changes: Any) -> Request:
    args: dict[str, Any] = {
        "model": SONNET,
        "system": CHAT_PROMPT.system,
        "messages": messages,
        "tools": TOOLS,
        "schema": Answer,
        "effort": ChatEffort.MEDIUM,
        "max_tokens": 16000,
    }
    return build_chat_request(**{**args, **changes})


class Spy:
    """A transport that counts the rounds that reach it."""

    def __init__(self, inner: ReplayTransport) -> None:
        self.inner = inner
        self.sent: list[Request] = []

    def send(self, request: Request) -> RawResponse:
        raise AssertionError("a chat round goes through send_blocks")

    def send_blocks(self, request: Request) -> BlockResponse:
        self.sent.append(request)
        return self.inner.send_blocks(request)


@pytest.fixture
def spy(gateway: Gateway) -> Spy:
    assert isinstance(gateway.transport, ReplayTransport)
    s = Spy(gateway.transport)
    gateway.transport = s
    return s


def rows(db: UserDatabase) -> list[LlmCallRow]:
    with closing(db.connect()) as con:
        return list(read_calls(con, db.ensure().id))


def spend(db: UserDatabase, cost: float, *, run_id: str | None = None) -> None:
    """An earlier call that cost `cost` dollars this month."""
    row = LlmCallRow(
        id=new_id(),
        owner_id=db.ensure().id,
        purpose="earlier",
        surface=LlmSurface.FUND,
        model_role=ModelRole.REASONING,
        model=SONNET,
        prompt_name="p",
        prompt_version="1",
        input_tokens=0,
        output_tokens=0,
        cache_read_tokens=0,
        cache_write_tokens=0,
        cost_usd=cost,
        cache_hit=False,
        grounded=True,
        attempts=1,
        latency_ms=0,
        run_id=run_id,
        ref_kind=None,
        ref_id=None,
        created_at=NOW,
    )
    with closing(db.connect()) as con:
        record_call(con, row)


# --- step 3: the request, and what is refused before sending -------------------------------------


def test_the_request_carries_the_tools_the_effort_and_the_history_in_order() -> None:
    request = build(SECOND, effort=ChatEffort.XHIGH, model="claude-opus-5-5")
    assert request["model"] == "claude-opus-5-5" and request["max_tokens"] == 16000
    assert request["system"][0]["text"] == CHAT_PROMPT.system

    # Tools: sorted by name whatever order the caller gave, strict, a closed schema; never forced.
    assert [t["name"] for t in request["tools"]] == ["company_snapshot", "metric_history"]
    assert build(SECOND, tools=list(reversed(TOOLS)))["tools"] == build(SECOND)["tools"]
    for tool in request["tools"]:
        assert tool["strict"] is True and tool["description"]
        assert tool["input_schema"]["additionalProperties"] is False
    assert request["tools"][1]["input_schema"]["required"] == ["company_id", "metric"]
    assert request["tool_choice"] == {"type": "auto"}

    # The effort is always sent, beside the answer's schema.
    assert request["output_config"]["effort"] == "xhigh"
    assert request["output_config"]["format"]["type"] == "json_schema"
    assert request["output_config"]["format"]["schema"]["additionalProperties"] is False

    # The history is the caller's, in order, and an assistant turn goes back block for block.
    assert [m["role"] for m in request["messages"]] == ["user", "assistant", "user"]
    assert [b["type"] for b in request["messages"][1]["content"]] == ["thinking", "tool_use"]
    assert request["messages"][1]["content"][0] == CALL[0]  # no mark on a thinking block
    assert request["messages"][1]["content"][1]["input"] == {"ticker": "EXMP"}
    for forbidden in ("thinking", "temperature", "top_p", "top_k", "stream", "fallbacks"):
        assert forbidden not in request
    assert build(SECOND) == build(SECOND)  # pure: the same arguments give the same body


def marks(request: Request) -> list[str]:
    """Where a request's cache breakpoints sit, in the order the API renders the prefix."""
    found = [f"tools.{i}" for i, t in enumerate(request.get("tools", [])) if "cache_control" in t]
    found += [f"system.{i}" for i, b in enumerate(request["system"]) if "cache_control" in b]
    for i, message in enumerate(request["messages"]):
        found += [
            f"messages.{i}.{j}" for j, b in enumerate(message["content"]) if "cache_control" in b
        ]
    return found


def unmarked(request: Request) -> Request:
    """The request as the model reads it: the same body with the cache marks taken off."""
    bare = {**request, "system": [{"type": "text", "text": request["system"][0]["text"]}]}
    bare["messages"] = [
        {
            **m,
            "content": [{k: v for k, v in b.items() if k != "cache_control"} for b in m["content"]],
        }
        for m in request["messages"]
    ]
    return bare


def test_a_round_is_the_one_before_plus_what_was_appended() -> None:
    """What a prompt cache needs: round two's prefix is round one's request, byte for byte."""
    first, second = unmarked(build(QUESTION)), unmarked(build(SECOND))
    assert canonical(second["tools"]) == canonical(first["tools"])
    assert canonical(second["system"]) == canonical(first["system"])
    assert canonical(second["messages"][:1]) == canonical(first["messages"])


# --- step 5: caching -----------------------------------------------------------------------------


def test_a_round_has_two_breakpoints_the_prefix_and_the_last_message() -> None:
    first = build(QUESTION)
    assert marks(first) == ["system.0", "messages.0.0"]
    assert first["system"][0]["cache_control"] == {"type": "ephemeral"}
    assert first["messages"][0]["content"][0]["cache_control"] == {"type": "ephemeral"}
    assert cache_ttls(first) == {"5m"}  # what the estimate prices the prompt's write at

    # The next round: the same prefix mark, and the other has moved to the new last block (the
    # tool's result). The earlier message is sent without one, as it was first written.
    second = build(SECOND)
    assert marks(second) == ["system.0", "messages.2.0"]
    assert second["messages"][2]["content"][0]["type"] == "tool_result"
    assert "cache_control" not in RESULT["content"][0]  # the caller's copy is never marked

    hour = build(SECOND, ttl="1h")
    assert marks(hour) == marks(second) and cache_ttls(hour) == {"1h"}
    assert hour["system"][0]["cache_control"] == {"type": "ephemeral", "ttl": "1h"}


def test_the_message_breakpoint_sits_on_the_last_block_that_can_carry_one() -> None:
    # A turn that ends in thinking (a thinking block can't be marked): the block before it.
    ends_in_thinking = [*QUESTION, {"role": "assistant", "content": [ANSWER[1], ANSWER[0]]}]
    assert marks(build(ends_in_thinking)) == ["system.0", "messages.1.0"]
    # An instruction added mid-conversation is last: the turn before it carries the mark.
    with_note = [*SECOND, {"role": "system", "content": "The build changed overnight."}]
    assert marks(build(with_note)) == ["system.0", "messages.2.0"]
    # Empty text can't be cached either.
    padded = [
        {"role": "user", "content": [{"type": "text", "text": "q"}, {"type": "text", "text": ""}]}
    ]
    assert marks(build(padded)) == ["system.0", "messages.0.0"]


def test_marks_a_caller_left_in_the_history_are_dropped() -> None:
    """The API allows four breakpoints; a long chat must not collect one per round."""
    stale = [
        {
            "role": "user",
            "content": [{"type": "text", "text": "q", "cache_control": {"type": "ephemeral"}}],
        },
        {"role": "assistant", "content": CALL},
        {
            "role": "user",
            "content": [{**RESULT["content"][0], "cache_control": {"type": "ephemeral"}}],
        },
        {"role": "assistant", "content": ANSWER},
        {"role": "user", "content": "And its margin?"},
    ]
    assert marks(build(stale)) == ["system.0", "messages.4.0"]

    # A mark nested inside a tool result's own blocks goes too; a tool call's input is the model's
    # and keeps every key, even one called `cache_control`.
    inner = {"type": "text", "text": "15.2%", "cache_control": {"type": "ephemeral", "ttl": "1h"}}
    call = {**CALL[1], "input": {"ticker": "EXMP", "cache_control": "a tool's own argument"}}
    nested = [
        *QUESTION,
        {"role": "assistant", "content": [CALL[0], call]},
        {"role": "user", "content": [{**RESULT["content"][0], "content": [inner]}]},
    ]
    request = build(nested)
    assert marks(request) == ["system.0", "messages.2.0"] and cache_ttls(request) == {"5m"}
    assert request["messages"][2]["content"][0]["content"] == [{"type": "text", "text": "15.2%"}]
    assert request["messages"][1]["content"][1]["input"] == call["input"]
    assert "cache_control" in inner  # the caller's own block is untouched


def test_a_string_message_is_sent_as_one_text_block_and_the_callers_copy_is_untouched() -> None:
    mine = [{"role": "user", "content": "hello"}, {"role": "assistant", "content": CALL}, RESULT]
    before = canonical(mine)
    request = build(mine)
    assert request["messages"][0]["content"][0]["type"] == "text"
    assert request["messages"][0]["content"][0]["text"] == "hello"
    request["messages"][1]["content"][1]["input"]["ticker"] = "changed"
    assert canonical(mine) == before


def test_with_no_tools_the_request_names_none() -> None:
    request = build(tools=[])
    assert "tools" not in request and "tool_choice" not in request
    assert request["output_config"]["effort"] == "medium"


def test_no_messages_or_two_tools_with_one_name_are_refused() -> None:
    with pytest.raises(ChatRequestError, match="at least one message"):
        build([])
    for malformed in ({"role": "user"}, {"role": "user", "content": None}, {"content": "hi"}):
        with pytest.raises(ChatRequestError, match="message 1 needs a role and its content"):
            build([*QUESTION, malformed])
    with pytest.raises(ChatRequestError, match="every content block is an object"):
        build([{"role": "user", "content": ["hi"]}])
    with pytest.raises(ChatRequestError, match="share a name"):
        build(tools=[TOOLS[0], TOOLS[0]])


def shape(name: str, *, optional: int = 0, unions: int = 0) -> type[BaseModel]:
    """An input with one required field, `optional` defaulted ones and `unions` `str | None`s."""
    fields: dict[str, Any] = {"ticker": (str, ...)}
    fields |= {f"o{i}": (int, 0) for i in range(optional)}
    fields |= {f"u{i}": (str | None, ...) for i in range(unions)}
    return create_model(name, **fields)


def test_schemas_past_the_apis_limits_are_refused_where_the_tools_are_defined() -> None:
    """20 strict tools, 24 optional parameters and 16 union-typed ones a request, the answer's
    schema included; the API answers 400 past any of them."""
    assert schema_load(build()["tools"][1]["input_schema"]) == (0, 0)
    nested = {
        "properties": {"rows": {"items": {"properties": {"v": {"type": ["number", "null"]}}}}}
    }
    assert schema_load(nested) == (2, 1)  # `rows` and `v` aren't required; `v` is a union
    # A property may be called anything: `properties` and `required` are names here, not keywords.
    named = build(
        tools=[ToolSpec("t", "d", create_model("N", properties=(str, ...), required=(str, ...)))]
    )
    assert schema_load(named["tools"][0]["input_schema"]) == (0, 0)
    # A union counts wherever it sits: in an array's items, and in a `$defs` model.
    listed = {"properties": {"xs": {"type": "array", "items": {"anyOf": [{"type": "integer"}]}}}}
    assert schema_load({**listed, "required": ["xs"]}) == (0, 1)

    def tools(n: int, **each: int) -> list[ToolSpec]:
        return [ToolSpec(f"t{i:02}", "d", shape(f"T{i}", **each)) for i in range(n)]

    assert len(build(tools=tools(20))["tools"]) == 20
    with pytest.raises(ChatRequestError, match="21 strict tools: the API takes at most 20"):
        build(tools=tools(21))
    assert build(tools=tools(4, optional=6))  # 24 optional parameters: the limit itself
    with pytest.raises(ChatRequestError, match="25 optional parameters"):
        build(tools=tools(5, optional=5))
    assert build(tools=tools(4, unions=4))
    with pytest.raises(ChatRequestError, match="17 union-typed parameters"):
        build(tools=[*tools(4, unions=4), ToolSpec("extra", "d", shape("E", unions=1))])
    # The answer's schema counts too.
    with pytest.raises(ChatRequestError, match="25 optional parameters"):
        build(tools=tools(4, optional=6), schema=shape("Wide", optional=1))


def test_a_round_comes_back_with_its_blocks_as_the_api_returned_them(
    gateway: Gateway, plant_round: RoundPlanter
) -> None:
    plant_round(CALL, messages=QUESTION, usage=Usage(1_200, 300))
    plant_round(ANSWER, messages=SECOND, stop_reason="end_turn")

    first = say(gateway)
    assert first.ok and first.stop_reason == "tool_use" and first.wants_tools
    assert first.blocks == CALL  # the signature, the empty thinking, the caller: all kept
    assert [u["name"] for u in first.tool_uses] == ["company_snapshot"]
    assert (first.model, first.effort) == (SONNET, ChatEffort.MEDIUM)
    assert (first.prompt_name, first.prompt_version) == ("test_chat", "1")
    assert first.usage == Usage(1_200, 300) and first.call_id is not None
    assert first.cost_usd == pytest.approx((1_200 * 2 + 300 * 10) / 1e6)

    # The caller appends the turn and the tool's result, and asks again: the second round.
    history = [*QUESTION, first.assistant_message(), RESULT]
    second = say(gateway, history)
    assert second.ok and second.stop_reason == "end_turn" and not second.wants_tools
    assert second.text == '{"answer": "ROIC was 15.2%."}' and second.tool_uses == []
    assert Answer.model_validate_json(second.text).answer == "ROIC was 15.2%."


def test_a_model_or_an_effort_the_chat_does_not_offer_is_refused_before_sending(
    gateway: Gateway, spy: Spy, user_db: UserDatabase, cfg: GatewayConfig
) -> None:
    with pytest.raises(ChatRequestError, match=r"not one of chat\.models"):
        say(gateway, model="claude-opus-4-8")
    with pytest.raises(ChatRequestError, match="not one of Anthropic"):
        say(gateway, effort="extreme")
    for level in ("low", "medium", "high", "xhigh", "max"):
        assert ChatEffort(level) in cfg.chat_efforts  # the five levels, and no others
    narrowed = Gateway(replace(cfg, chat_efforts=(ChatEffort.LOW,)), spy, user_db)
    with pytest.raises(ChatRequestError, match=r"not one of chat\.efforts"):
        say(narrowed, effort="high")
    unset = Gateway(replace(cfg, chat_models=(), chat_efforts=()), spy, user_db)
    with pytest.raises(ChatRequestError, match="chat block is not set"):
        say(unset)
    assert spy.sent == [] and rows(user_db) == []


def test_without_a_key_a_round_is_the_plain_view(cfg: GatewayConfig, user_db: UserDatabase) -> None:
    got = say(Gateway(cfg, None, user_db, clock=lambda: NOW))
    assert got.plain_reason is PlainReason.NO_API_KEY and not got.ok and not got.wants_tools
    assert got.blocks == [] and got.call_id is None and got.cost_usd == 0.0
    assert rows(user_db) == []


def test_without_thinking_leaves_out_the_thinking_and_nothing_else() -> None:
    history = [*SECOND, {"role": "assistant", "content": ANSWER}]
    bare = without_thinking(history)
    assert [m["role"] for m in bare] == ["user", "assistant", "user", "assistant"]
    assert bare[0] == QUESTION[0] and bare[2] == RESULT
    assert bare[1]["content"] == [CALL[1]] and bare[3]["content"] == [ANSWER[1]]
    assert history[1]["content"] == CALL  # the caller's history still has it


# --- step 4: caps and metering -------------------------------------------------------------------


def test_each_round_writes_one_row(
    gateway: Gateway, user_db: UserDatabase, plant_round: RoundPlanter
) -> None:
    usage = Usage(400, 300, cache_read_tokens=2_000, cache_write_tokens=500)
    plant_round(CALL, messages=QUESTION, usage=usage)
    plant_round(ANSWER, messages=SECOND, stop_reason="end_turn", model=HAIKU)

    first = say(gateway, run_id="reply-1", ref_id="chat-9")
    say(gateway, SECOND, model=HAIKU, run_id="reply-1", ref_id="chat-9")
    one, two = rows(user_db)
    assert one.id == first.call_id
    assert (one.purpose, one.ref_kind, one.ref_id, one.run_id) == (
        "nebula_chat",
        "conversation",
        "chat-9",
        "reply-1",
    )
    assert (one.surface, one.model_role, one.model) == (
        LlmSurface.RESEARCH,
        ModelRole.REASONING,
        SONNET,
    )
    assert (one.prompt_name, one.prompt_version) == ("test_chat", "1")
    assert (one.input_tokens, one.output_tokens) == (400, 300)
    assert (one.cache_read_tokens, one.cache_write_tokens) == (2_000, 500)
    assert one.cost_usd == pytest.approx(first.cost_usd)
    assert first.cost_usd == pytest.approx((400 * 2 + 300 * 10 + 2_000 * 0.10 + 500 * 2.50) / 1e6)
    assert (one.attempts, one.grounded, one.cache_hit, one.batch_id) == (1, None, False, None)
    # The model is chosen by id; the role it is metered under follows from it.
    assert (two.model, two.model_role, two.purpose) == (HAIKU, ModelRole.FAST, "nebula_chat")


def test_a_round_past_the_run_cap_is_refused_mid_conversation(
    cfg: GatewayConfig, recordings: Path, user_db: UserDatabase, plant_round: RoundPlanter
) -> None:
    """A reply may spend $0.20 here. Its first round costs $0.052; the second could cost up to
    $0.16 more (all of max_tokens), so it isn't sent."""
    plant_round(CALL, messages=QUESTION, usage=Usage(1_000, 5_000))
    spy = Spy(ReplayTransport(recordings))
    gateway = Gateway(replace(cfg, run_budget_usd=0.20), spy, user_db, clock=lambda: NOW)

    first = say(gateway, run_id="reply-1")
    assert first.ok and first.cost_usd == pytest.approx(0.052)
    second = say(gateway, [*QUESTION, first.assistant_message(), RESULT], run_id="reply-1")
    assert second.plain_reason is PlainReason.RUN_BUDGET and second.blocks == []
    assert second.call_id is None and "run budget" in second.messages[0]
    assert len(spy.sent) == 1 and len(rows(user_db)) == 1

    # Another reply is another run: its first round goes.
    assert say(gateway, run_id="reply-2").ok and len(spy.sent) == 2


def test_the_monthly_cap_and_a_model_with_no_price_stop_a_round_before_sending(
    gateway: Gateway, spy: Spy, user_db: UserDatabase, cfg: GatewayConfig
) -> None:
    unpriced = Gateway(replace(cfg, chat_models=("claude-new",)), spy, user_db, clock=lambda: NOW)
    assert say(unpriced, model="claude-new").plain_reason is PlainReason.UNPRICED
    spend(user_db, 99.99)
    over = say(gateway)
    assert over.plain_reason is PlainReason.MONTHLY_BUDGET and over.budget_warning
    assert spy.sent == [] and len(rows(user_db)) == 1  # only the earlier spend


def test_the_spend_ladder_never_holds_a_round(
    gateway: Gateway, user_db: UserDatabase, plant_round: RoundPlanter
) -> None:
    """Past the ladder's last step ($96 of $100) only work a person started runs: a chat is."""
    plant_round(CALL, messages=QUESTION)
    spend(user_db, 97.00)
    got = say(gateway)
    assert got.ok and got.budget_warning
    with closing(user_db.connect()) as con:
        assert con.execute("SELECT COUNT(*) FROM llm_ladder_events").fetchone()[0] == 0


def test_a_round_in_flight_is_reserved_at_its_estimate(
    cfg: GatewayConfig, recordings: Path, user_db: UserDatabase, plant_round: RoundPlanter
) -> None:
    plant_round(CALL, messages=QUESTION, usage=Usage(1_000, 100))
    seen: list[float] = []

    class Peek(Spy):
        def send_blocks(self, request: Request) -> BlockResponse:
            with closing(user_db.connect()) as con:
                seen.append(month_to_date(con, user_db.ensure().id, NOW))
            return super().send_blocks(request)

    gateway = Gateway(cfg, Peek(ReplayTransport(recordings)), user_db, clock=lambda: NOW)
    got = say(gateway)
    estimate = estimate_cost(cfg.prices[SONNET], build(max_tokens=cfg.max_tokens[CHAT_PURPOSE]))
    assert estimate is not None and seen == [pytest.approx(estimate)]
    assert estimate > 16_000 * 10 / 1e6  # all of max_tokens at the output price, plus the prompt
    assert rows(user_db)[0].cost_usd == pytest.approx(got.cost_usd) == pytest.approx(0.003)


def test_a_refused_request_costs_nothing_and_one_lost_in_transit_keeps_its_estimate(
    cfg: GatewayConfig, user_db: UserDatabase
) -> None:
    class Failing:
        def __init__(self, error: Exception) -> None:
            self.error = error

        def send(self, request: Request) -> RawResponse:
            raise AssertionError("a chat round goes through send_blocks")

        def send_blocks(self, request: Request) -> BlockResponse:
            raise self.error

    refused = say(Gateway(cfg, Failing(ModelCallError("API 400: bad tool")), user_db))
    assert refused.plain_reason is PlainReason.MODEL_ERROR and refused.cost_usd == 0.0
    assert refused.messages == ["API 400: bad tool"] and refused.call_id is not None
    lost = say(Gateway(cfg, Failing(ModelCallUncertainError("API connection failed")), user_db))
    assert lost.plain_reason is PlainReason.MODEL_ERROR and lost.cost_usd > 0.16
    assert [r.cost_usd for r in rows(user_db)] == [0.0, pytest.approx(lost.cost_usd)]

    with pytest.raises(RuntimeError, match="disk full"):
        say(Gateway(cfg, Failing(RuntimeError("disk full")), user_db))
    assert rows(user_db)[-1].cost_usd == pytest.approx(
        lost.cost_usd
    )  # billing unknown: the estimate


def test_the_estimate_counts_the_tools_and_leaves_existing_requests_as_they_were() -> None:
    with_tools, without = build(), build(tools=[])
    assert estimate_input_tokens(with_tools) > estimate_input_tokens(without)
    old = build_request(
        model=SONNET, prompt=PROMPT, inputs={"a": "1"}, context=None, schema=Note, max_tokens=400
    )
    counted = canonical({"system": old["system"], "messages": old["messages"]})
    assert estimate_input_tokens(old) == -(-len(counted) // 2)


def test_usage_shows_chat_rounds_under_their_model(db_dir: Path, tmp_path: Path) -> None:
    """`glint llm usage --by purpose --by model`, on rows two real rounds wrote."""
    cfg = gateway_config(tmp_path)
    folder = tmp_path / "recordings"
    plant_chat_round(cfg, folder, CALL, messages=QUESTION, usage=Usage(1_000, 5_000))
    plant_chat_round(cfg, folder, CALL, messages=QUESTION, model=HAIKU)
    gateway = Gateway(cfg, ReplayTransport(folder), UserDatabase(db_dir / "user.sqlite"))
    assert say(gateway).ok and say(gateway, model=HAIKU).ok

    result = runner.invoke(app, ["llm", "usage", "--by", "purpose", "--by", "model"])
    assert result.exit_code == 0, result.output
    lines = [line.split() for line in result.output.splitlines()]
    assert ["nebula_chat", SONNET, "1", "0", "$0.0520"] in [line[:5] for line in lines]
    assert ["nebula_chat", HAIKU, "1"] in [line[:3] for line in lines]
    assert actual_cost(cfg.prices[SONNET], Usage(1_000, 5_000)) == pytest.approx(0.052)


# --- step 6: refusals and stops ------------------------------------------------------------------


def test_only_a_tool_call_or_the_end_of_the_turn_carries_on() -> None:
    assert stop_outcome("tool_use", None, 16_000, CALL) == (None, None)
    assert stop_outcome("end_turn", None, 16_000, ANSWER) == (None, None)
    assert stop_outcome("refusal", "cyber", 16_000, []) == (PlainReason.REFUSAL, "refused (cyber)")
    assert stop_outcome("refusal", None, 16_000, []) == (PlainReason.REFUSAL, "refused")
    # A turn with nothing the next request could be built on is not a round to carry on from.
    blank = [{"type": "text", "text": "  "}]
    for stop, blocks, words in (
        ("tool_use", ANSWER, "sent no call"),
        ("tool_use", [], "sent no call"),
        ("end_turn", [CALL[0]], "no answer"),
        ("end_turn", [CALL[0], *blank], "no answer"),
    ):
        reason, message = stop_outcome(stop, None, 16_000, blocks)
        assert reason is PlainReason.MODEL_ERROR and message is not None and words in message
    for stop, words in (
        ("max_tokens", "cut off at max_tokens (16000)"),
        ("pause_turn", "only a server tool's loop pauses"),
        ("model_context_window_exceeded", "filled the model's context window"),
        ("stop_sequence", "unexpected stop reason 'stop_sequence'"),
        (None, "unexpected stop reason None"),
    ):
        reason, message = stop_outcome(stop, None, 16_000, ANSWER)
        assert reason is PlainReason.MODEL_ERROR and message is not None and words in message


STOPPED_SHORT: list[tuple[str, str | None, PlainReason, str]] = [
    ("refusal", "general_harms", PlainReason.REFUSAL, "refused (general_harms)"),
    ("max_tokens", None, PlainReason.MODEL_ERROR, "cut off at max_tokens"),
    ("pause_turn", None, PlainReason.MODEL_ERROR, "paused"),
    ("model_context_window_exceeded", None, PlainReason.MODEL_ERROR, "context window"),
]


@pytest.mark.parametrize("case", STOPPED_SHORT, ids=[c[0] for c in STOPPED_SHORT])
def test_a_round_that_stopped_short_is_a_plain_reason_paid_for_once(
    gateway: Gateway,
    spy: Spy,
    user_db: UserDatabase,
    plant_round: RoundPlanter,
    case: tuple[str, str | None, PlainReason, str],
) -> None:
    stop, category, reason, words = case
    cut = [CALL[0], {"type": "text", "text": '{"answer": "ROIC was', "citations": None}]
    plant_round(
        cut, messages=QUESTION, stop_reason=stop, refusal_category=category, usage=Usage(1_000, 500)
    )
    got = say(gateway)
    assert got.plain_reason is reason and words in got.messages[0]
    assert got.stop_reason == stop and not got.ok and not got.wants_tools
    assert got.blocks == [] and got.text == ""  # nothing to append, nothing to show
    # Asked once, never again by the gateway; what it used is billed and metered.
    assert len(spy.sent) == 1
    (row,) = rows(user_db)
    assert row.id == got.call_id and row.attempts == 1 and row.grounded is None
    assert row.cost_usd == pytest.approx(got.cost_usd) == pytest.approx(0.007)


def test_an_empty_turn_is_a_plain_reason_not_a_round_to_append(
    gateway: Gateway, user_db: UserDatabase, plant_round: RoundPlanter
) -> None:
    plant_round([CALL[0]], messages=QUESTION, stop_reason="end_turn", usage=Usage(1_000, 500))
    got = say(gateway)
    assert got.plain_reason is PlainReason.MODEL_ERROR and got.messages == [
        "the model ended its turn with no answer"
    ]
    assert got.blocks == [] and rows(user_db)[0].cost_usd == pytest.approx(0.007)


# --- review fixes --------------------------------------------------------------------------------


def test_a_round_must_name_the_reply_it_belongs_to(gateway: Gateway, spy: Spy) -> None:
    """The run cap bounds a reply's rounds only if every round carries the reply's run id."""
    with pytest.raises(ChatRequestError, match="needs the run_id"):
        gateway.converse(
            prompt=CHAT_PROMPT,
            messages=QUESTION,
            tools=TOOLS,
            schema=Answer,
            model=SONNET,
            effort=ChatEffort.MEDIUM,
            run_id="",
        )
    assert spy.sent == []


def test_a_transport_that_cannot_return_blocks_is_an_error_before_anything_is_reserved(
    cfg: GatewayConfig, user_db: UserDatabase
) -> None:
    class TextOnly:
        def send(self, request: Request) -> RawResponse:
            raise AssertionError("never asked")

    with pytest.raises(LlmError, match="can't hold a conversation"):
        say(Gateway(cfg, TextOnly(), user_db))
    assert rows(user_db) == []


def test_a_long_haiku_chat_stops_as_unpriced(gateway: Gateway, spy: Spy) -> None:
    """Config prices Haiku 5.5 up to 100,000 prompt tokens, and the estimate counts characters
    ÷ 2: past about 200,000 characters a Haiku round is not sent (the recorded known limit)."""
    long_history = [{"role": "user", "content": "x" * 210_000}]
    got = say(gateway, long_history, model=HAIKU)
    assert got.plain_reason is PlainReason.UNPRICED and spy.sent == []
    assert "beyond its price" in got.messages[0]


def test_the_estimate_counts_the_answers_schema_for_a_round() -> None:
    request = build()
    counted = canonical({k: request[k] for k in ("system", "messages", "tools", "output_config")})
    assert estimate_input_tokens(request) == -(-len(counted) // 2)
