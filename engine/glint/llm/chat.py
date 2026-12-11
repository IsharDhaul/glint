"""One round of a conversation: what `Gateway.converse` sends, and what it hands back.

    round = gateway.converse(
        prompt=prompt, messages=history, tools=TOOLS, schema=Answer,
        model="claude-sonnet-5-5", effort=ChatEffort.MEDIUM, run_id=reply_id, ref_id=chat_id,
    )
    if round.plain_reason is not None:   # a cap, a refusal, a cut-off: no blocks to keep
        ...
    history.append(round.assistant_message())   # exactly as the API returned it
    if round.wants_tools:                        # answer every call, together, then ask again
        ...
    else:                                        # `round.text` is the answer's JSON
        ...

The gateway asks once and never loops: the loop, the tools and grounding are the caller's
(docs/nebula/CHAT.md §3). docs/decisions/WT-70.md has the dated reasoning for the request:

- **Tools** go out with `tool_choice: auto` and `strict: true`, sorted by name so the same set is
  always the same bytes. A forced choice is a 400 on Sonnet 5.5 and Opus 5.5.
- **Effort** is always sent (`output_config.effort`): the models' own defaults differ.
- **Thinking** is left to the model (adaptive). Its blocks come back with empty text and a
  signature, and go back unchanged: the caller appends `round.blocks` and never edits them.
- **Caching.** Two breakpoints: the end of `system` (which covers the tools, since the API
  renders tools first) and the last block of the last message, so each round reads the whole
  earlier conversation from the cache and writes only what is new.
- **Stops.** Only `tool_use` and `end_turn` carry a conversation on. A refusal, a round cut off
  at `max_tokens`, a paused turn and a full context window each come back as a plain reason.
- **`system` and `tools` must be the same on every round of a conversation.** A thinking block is
  tied to everything sent before it; change the system prompt or a tool and the API may refuse
  the history. What changes between replies goes in a message at the end.
"""

import copy
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal, cast

from pydantic import BaseModel

from glint.contracts.enums import ChatEffort
from glint.llm.reasons import PlainReason
from glint.llm.transport import LlmError, Request, Usage, output_schema

Block = dict[str, Any]
Message = dict[str, Any]

CHAT_PURPOSE = "nebula_chat"
"""The purpose a chat round is metered under, and its key in `max_tokens` (config/llm.yaml)."""

# Anthropic's limits on the strict schemas of one request: its strict tools, and its optional and
# union-typed parameters counted across every tool's input and the answer's schema. Past any of
# them the API answers 400 (build-with-claude/structured-outputs, "Schema complexity limits",
# read 2026-12-11). Checked here so a tool set that can't be sent fails where it is defined.
MAX_STRICT_TOOLS = 20
MAX_OPTIONAL_PARAMETERS = 24
MAX_UNION_PARAMETERS = 16

# Blocks a cache breakpoint may sit on. A thinking block can't carry one (it is cached as part of
# the turn it belongs to), so the breakpoint goes on the nearest block before it that can.
_CACHEABLE = frozenset({"text", "tool_use", "tool_result", "image", "document"})
_THINKING = frozenset({"thinking", "redacted_thinking"})


class ChatRequestError(LlmError):
    """A round that can't be asked as given (a model or effort the chat doesn't offer, no
    messages or a malformed one, no run id, two tools with one name, schemas past the API's
    limits). Raised before anything is sent or reserved."""

    code = "LLM_CHAT_REQUEST"


@dataclass(frozen=True)
class ToolSpec:
    """A tool the model may call: its name, when to call it, and its input as a pydantic model.

    The input model becomes a strict JSON schema (`additionalProperties: false`, every field
    required), so a call's `input` always validates against the model.
    """

    name: str
    description: str
    input: type[BaseModel]

    def param(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "input_schema": output_schema(self.input),
            "strict": True,
        }


@dataclass(frozen=True)
class Round:
    """What one round gave: the API's blocks, or `plain_reason` and no blocks worth keeping."""

    blocks: list[Block]  # every content block, in order, exactly as the API returned it
    stop_reason: str | None
    plain_reason: PlainReason | None
    model: str
    effort: ChatEffort
    prompt_name: str
    prompt_version: str
    usage: Usage
    cost_usd: float
    call_id: str | None  # the llm_calls row; None when nothing was sent
    budget_warning: bool = False
    messages: list[str] = field(default_factory=list[str])

    @property
    def ok(self) -> bool:
        return self.plain_reason is None

    @property
    def wants_tools(self) -> bool:
        """The model stopped to call tools: answer every call in one user message, then ask
        again."""
        return self.ok and self.stop_reason == "tool_use"

    @property
    def tool_uses(self) -> list[Block]:
        return [b for b in self.blocks if b.get("type") == "tool_use"]

    @property
    def text(self) -> str:
        """The text blocks joined: on a round that ends the turn, the answer's JSON."""
        return "".join(str(b.get("text", "")) for b in self.blocks if b.get("type") == "text")

    def assistant_message(self) -> Message:
        """The round as the next request's assistant turn, unchanged (thinking blocks included)."""
        return {"role": "assistant", "content": copy.deepcopy(self.blocks)}


def stop_outcome(
    stop_reason: str | None,
    refusal_category: str | None,
    max_tokens: int,
    blocks: Sequence[Mapping[str, Any]],
) -> tuple[PlainReason | None, str | None]:
    """What a round's stop reason means for the caller: (None, None) to carry on, else the plain
    reason and its words. Only `tool_use` with a call in it and `end_turn` with an answer in it
    carry on: a turn with neither has nothing the next request could be built on.

    None of the others is sent again by the gateway: a refusal would be refused again, a round
    cut off at `max_tokens` would be cut off again at the same price, and a turn only pauses
    (`pause_turn`) when a server tool's loop does, which the gateway never sends.
    """
    if stop_reason == "tool_use":
        if any(b.get("type") == "tool_use" for b in blocks):
            return None, None
        return PlainReason.MODEL_ERROR, "the model stopped to call a tool and sent no call"
    if stop_reason == "end_turn":
        if any(b.get("type") == "text" and str(b.get("text", "")).strip() for b in blocks):
            return None, None
        return PlainReason.MODEL_ERROR, "the model ended its turn with no answer"
    if stop_reason == "refusal":
        category = f" ({refusal_category})" if refusal_category else ""
        return PlainReason.REFUSAL, f"refused{category}"
    if stop_reason == "max_tokens":
        return PlainReason.MODEL_ERROR, (
            f"the round was cut off at max_tokens ({max_tokens}), which thinking and the answer "
            "share; a lower effort thinks less"
        )
    if stop_reason == "pause_turn":
        return PlainReason.MODEL_ERROR, (
            "the turn paused (pause_turn): only a server tool's loop pauses, and the gateway "
            "sends none"
        )
    if stop_reason == "model_context_window_exceeded":
        return PlainReason.MODEL_ERROR, "the conversation filled the model's context window"
    return PlainReason.MODEL_ERROR, f"unexpected stop reason {stop_reason!r}"


def schema_load(schema: object) -> tuple[int, int]:
    """(optional parameters, union-typed schemas) in a JSON schema: a property not listed in its
    object's `required`, and any schema typed `anyOf` or with a list of types (`str | None` is
    one), wherever it sits (nested objects, array items, `$defs`).

    The schema is walked by its keywords, so a property that happens to be called `properties`
    or `required` is a property like any other.
    """
    optional = unions = 0
    stack: list[object] = [schema]
    while stack:
        node = stack.pop()
        if not isinstance(node, dict):
            continue
        obj = cast(dict[str, object], node)
        unions += "anyOf" in obj or isinstance(obj.get("type"), list)
        properties = obj.get("properties")
        if isinstance(properties, dict):
            required = obj.get("required")
            listed = set(cast(list[str], required)) if isinstance(required, list) else set[str]()
            specs = cast(dict[str, object], properties)
            optional += sum(name not in listed for name in specs)
            stack.extend(specs.values())
        stack.append(obj.get("items"))
        for key in ("anyOf", "allOf", "oneOf", "prefixItems"):
            members = obj.get(key)
            if isinstance(members, list):
                stack.extend(cast(list[object], members))
        for key in ("$defs", "definitions"):
            defs = obj.get(key)
            if isinstance(defs, dict):
                stack.extend(cast(dict[str, object], defs).values())
    return optional, unions


def _check_schema_limits(request: Request) -> None:
    tools = cast(list[dict[str, Any]], request.get("tools", []))
    schemas = [t["input_schema"] for t in tools]
    schemas.append(request["output_config"]["format"]["schema"])
    loads = [schema_load(s) for s in schemas]
    optional, unions = sum(o for o, _ in loads), sum(u for _, u in loads)
    for count, limit, what in (
        (len(tools), MAX_STRICT_TOOLS, "strict tools"),
        (optional, MAX_OPTIONAL_PARAMETERS, "optional parameters across the tools and the answer"),
        (unions, MAX_UNION_PARAMETERS, "union-typed parameters across the tools and the answer"),
    ):
        if count > limit:
            raise ChatRequestError(f"{count} {what}: the API takes at most {limit} in one request")


def _content(index: int, message: Mapping[str, Any]) -> list[Block]:
    """A message's content as blocks, with no cache marks: a string becomes one text block, so a
    message is the same JSON whether or not it is the one that carries the breakpoint.

    A mark is dropped from a block and from the blocks nested in a tool result. A tool call's
    `input` is the model's own and is never touched, whatever its keys are called.
    """
    content = message.get("content")
    if not isinstance(message.get("role"), str) or not isinstance(content, str | list):
        raise ChatRequestError(f"message {index} needs a role and its content (text or blocks)")
    if isinstance(content, str):
        return [{"type": "text", "text": content}]
    blocks = copy.deepcopy(cast(list[object], content))
    for block in blocks:
        if not isinstance(block, dict):
            raise ChatRequestError(f"message {index}: every content block is an object")
        marked = cast(Block, block)
        marked.pop("cache_control", None)
        nested = marked.get("content")
        for inner in cast(list[object], nested) if isinstance(nested, list) else []:
            if isinstance(inner, dict):
                cast(Block, inner).pop("cache_control", None)
    return cast(list[Block], blocks)


def chat_messages(
    messages: Sequence[Mapping[str, Any]], breakpoint_: Mapping[str, Any]
) -> list[Message]:
    """The caller's messages as sent: copies, in order, with one cache breakpoint on the last
    block that can carry one (the caller's own are never changed, and any mark they carry is
    dropped, so a request has two breakpoints however long the chat)."""
    out: list[Message] = [{**m, "content": _content(i, m)} for i, m in enumerate(messages)]
    for message in reversed(out):
        if message.get("role") == "system":
            continue  # an instruction added mid-conversation: mark the turn before it
        for block in reversed(cast(list[Block], message["content"])):
            kind = block.get("type")
            if kind in _CACHEABLE and (kind != "text" or block.get("text")):
                block["cache_control"] = dict(breakpoint_)
                return out
    return out


def build_chat_request(
    *,
    model: str,
    system: str,
    messages: Sequence[Mapping[str, Any]],
    tools: Sequence[ToolSpec],
    schema: type[BaseModel],
    effort: ChatEffort,
    max_tokens: int,
    ttl: Literal["5m", "1h"] = "5m",
) -> Request:
    """The exact body sent for one round. Pure: the same arguments give the same bytes, and a
    round's request is the previous round's plus what was appended (and a moved breakpoint).

    `ttl` is the breakpoints' lifetime, the gateway's one setting (`cache.context_ttl`): "5m" is
    sent as the bare `{"type": "ephemeral"}`.
    """
    if not messages:
        raise ChatRequestError("a round needs at least one message")
    names = [t.name for t in tools]
    if len(set(names)) != len(names):
        raise ChatRequestError(f"two tools share a name: {sorted(names)}")
    breakpoint_: dict[str, Any] = {"type": "ephemeral"}
    if ttl == "1h":
        breakpoint_["ttl"] = "1h"
    request: Request = {
        "model": model,
        "max_tokens": max_tokens,
        "system": [{"type": "text", "text": system, "cache_control": dict(breakpoint_)}],
        "messages": chat_messages(messages, breakpoint_),
        "output_config": {
            "effort": effort.value,
            "format": {"type": "json_schema", "schema": output_schema(schema)},
        },
    }
    if tools:
        request["tools"] = [t.param() for t in sorted(tools, key=lambda t: t.name)]
        request["tool_choice"] = {"type": "auto"}
    _check_schema_limits(request)
    return request


def without_thinking(messages: Sequence[Mapping[str, Any]]) -> list[Message]:
    """The messages with every thinking block left out (text and tool calls stay).

    For a conversation whose `system` or `tools` are no longer the ones its thinking was produced
    under (a newer prompt version, a tool added since): sent as it is, the API may refuse it.
    Leaving out all of the thinking is always allowed; leaving out some from the middle is not.
    """
    out: list[Message] = []
    for m in messages:
        content = m["content"]
        if isinstance(content, str):
            out.append(dict(m))
            continue
        kept = [copy.deepcopy(b) for b in content if b.get("type") not in _THINKING]
        if kept:
            out.append({**m, "content": kept})
    return out
