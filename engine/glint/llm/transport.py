"""How a request reaches a model: live (the Anthropic SDK), record (live, and saved) or replay.

This module is the only one that imports `anthropic` (PLAN.md §4.5; a test enforces it for the
package as a whole). A request is a plain dict, exactly the body sent to `messages.create`, so a
recording's key is a hash of what was sent: change the prompt, the model or the schema and the
recording no longer matches. Replay never touches the network, and a missing recording raises.
"""

import hashlib
import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Protocol, cast

import anthropic
from anthropic.types import Message, TextBlock
from pydantic import BaseModel

from glint.core.errors import GlintError
from glint.llm.store import write_json_atomic

Request = dict[str, Any]

RECORDING_FORMAT = 1


class LlmError(GlintError):
    code = "LLM"


class MissingRecordingError(LlmError):
    """Replay found no recording for a request. Record it (`glint llm record`), or fix the test."""

    code = "LLM_MISSING_RECORDING"


class ModelCallError(LlmError):
    """The API refused or failed the request (after the SDK's own retries)."""

    code = "LLM_CALL_FAILED"


@dataclass(frozen=True)
class Usage:
    input_tokens: int
    output_tokens: int
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0  # every cache write, both TTLs
    cache_write_1h_tokens: int = 0  # the one-hour share of cache_write_tokens (WT-68)

    @property
    def prompt_tokens(self) -> int:
        """Every input token, cached or not (the size Haiku's price tiers count)."""
        return self.input_tokens + self.cache_read_tokens + self.cache_write_tokens

    def __add__(self, other: "Usage") -> "Usage":
        return Usage(
            self.input_tokens + other.input_tokens,
            self.output_tokens + other.output_tokens,
            self.cache_read_tokens + other.cache_read_tokens,
            self.cache_write_tokens + other.cache_write_tokens,
            self.cache_write_1h_tokens + other.cache_write_1h_tokens,
        )


ZERO_USAGE = Usage(0, 0, 0, 0)


@dataclass(frozen=True)
class RawResponse:
    """What the gateway keeps from an API response: the text, why it stopped, and its usage."""

    model: str
    text: str
    stop_reason: str | None
    usage: Usage

    def to_json(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_json(cls, data: dict[str, Any]) -> "RawResponse":
        return cls(
            model=data["model"],
            text=data["text"],
            stop_reason=data["stop_reason"],
            usage=Usage(**data["usage"]),
        )


class Transport(Protocol):
    def send(self, request: Request) -> RawResponse: ...


def canonical(obj: object) -> str:
    """Deterministic JSON (sorted keys, no spaces): the bytes every hash is built from.

    Non-JSON values (dates, Decimals) become `str(value)`, as `render_inputs` writes them into
    the prompt, so the hash covers exactly what the model reads.
    """
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)


def request_key(request: Request) -> str:
    return hashlib.sha256(canonical(request).encode()).hexdigest()


class AnthropicTransport:
    """The live path. Constructing it opens nothing; replay never builds one."""

    def __init__(self, api_key: str, timeout_s: float = 120.0) -> None:
        self._client = anthropic.Anthropic(api_key=api_key, timeout=timeout_s)

    def send(self, request: Request) -> RawResponse:
        try:
            # A dict body can't pick an overload; non-streaming create returns a Message.
            create = self._client.messages.create  # pyright: ignore[reportUnknownMemberType]
            msg = cast(Message, create(**request))
        except anthropic.APIStatusError as exc:
            raise ModelCallError(f"API {exc.status_code}: {exc.message}") from exc
        except anthropic.APIConnectionError as exc:
            raise ModelCallError(f"API connection failed: {exc}") from exc
        text = "".join(b.text for b in msg.content if isinstance(b, TextBlock))
        u = msg.usage
        written_1h = u.cache_creation.ephemeral_1h_input_tokens if u.cache_creation else 0
        return RawResponse(
            model=msg.model,
            text=text,
            stop_reason=msg.stop_reason,
            usage=Usage(
                input_tokens=u.input_tokens,
                output_tokens=u.output_tokens,
                cache_read_tokens=u.cache_read_input_tokens or 0,
                cache_write_tokens=u.cache_creation_input_tokens or 0,
                cache_write_1h_tokens=written_1h or 0,
            ),
        )


def output_schema(model: type[BaseModel]) -> dict[str, Any]:
    """A pydantic model as the JSON schema `output_config.format` accepts (SDK 2.x transform:
    `additionalProperties: false`, every field required, unsupported constraints moved into
    descriptions). The answer is validated against the original model afterwards."""
    return anthropic.transform_schema(model)


def recording_path(folder: Path, request: Request) -> Path:
    return folder / f"{request_key(request)}.json"


class ReplayTransport:
    """Answers from recordings in `folder` (a suite under `engine/tests/fixtures/llm/`)."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder

    def send(self, request: Request) -> RawResponse:
        path = recording_path(self.folder, request)
        if not path.exists():
            raise MissingRecordingError(
                f"no recording {path.name} in {self.folder} for model {request.get('model')!r}; "
                "record it with `glint llm record <suite>` (costs money)"
            )
        data = json.loads(path.read_text())
        return RawResponse.from_json(data["response"])


class RecordingTransport:
    """Live, and every answer saved where replay will look for it."""

    def __init__(self, inner: Transport, folder: Path) -> None:
        self.inner = inner
        self.folder = folder

    def send(self, request: Request) -> RawResponse:
        response = self.inner.send(request)
        write_recording(self.folder, request, response, note="recorded live")
        return response


class FillMissingTransport:
    """Replay what is recorded; send only the requests with no recording, and save those.

    For re-recording part of a suite (WT-68: the PM turn moved to another model): requests that
    didn't change keep their answers, so a suite's other turns aren't paid for or moved.
    """

    def __init__(self, inner: Transport, folder: Path) -> None:
        self.replay = ReplayTransport(folder)
        self.record = RecordingTransport(inner, folder)
        self.sent = 0

    def send(self, request: Request) -> RawResponse:
        if recording_path(self.replay.folder, request).exists():
            return self.replay.send(request)
        self.sent += 1
        return self.record.send(request)


def write_recording(folder: Path, request: Request, response: RawResponse, note: str) -> Path:
    path = recording_path(folder, request)
    write_json_atomic(
        path,
        {
            "format": RECORDING_FORMAT,
            "note": note,
            "request": request,
            "response": response.to_json(),
        },
    )
    return path
