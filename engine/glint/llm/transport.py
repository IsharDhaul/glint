"""How a request reaches a model: live (the Anthropic SDK), record (live, and saved) or replay.

This module is the only one that imports `anthropic` (PLAN.md §4.5; a test enforces it for the
package as a whole). A request is a plain dict, exactly the body sent to `messages.create`, so a
recording's key is a hash of what was sent: change the prompt, the model or the schema and the
recording no longer matches. Replay never touches the network, and a missing recording raises.
"""

import hashlib
import json
from collections.abc import Generator, Sequence
from contextlib import contextmanager, suppress
from dataclasses import asdict, dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any, Protocol, cast

import anthropic
from anthropic.types import Message, TextBlock
from anthropic.types.messages import MessageBatch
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


class BatchSubmitUncertainError(ModelCallError):
    """Submitting a batch failed in transit (a timeout, a dropped connection): it may have been
    accepted and billed, so its reservations stay (erring high, WT-21)."""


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
        return _raw(msg)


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


# --- Message Batches (WT-68 step 3) -------------------------------------------------------------


class BatchStatus(StrEnum):
    IN_PROGRESS = "in_progress"  # also "canceling": results aren't final yet
    ENDED = "ended"


@dataclass(frozen=True)
class BatchResult:
    """One request's outcome: a response, or why there is none (errored, canceled, expired)."""

    custom_id: str
    response: RawResponse | None
    error: str | None


class BatchTransport(Protocol):
    def submit(self, items: Sequence[tuple[str, Request]]) -> str: ...
    def status(self, batch_id: str) -> BatchStatus: ...
    def results(self, batch_id: str) -> list[BatchResult]: ...
    def cancel(self, batch_id: str) -> None: ...


class AnthropicBatchTransport:
    """The live batch path: `messages.batches` create, retrieve, results and cancel."""

    def __init__(self, api_key: str, timeout_s: float = 120.0) -> None:
        self._client = anthropic.Anthropic(api_key=api_key, timeout=timeout_s)

    def submit(self, items: Sequence[tuple[str, Request]]) -> str:
        requests = [{"custom_id": cid, "params": body} for cid, body in items]
        try:
            create = self._client.messages.batches.create  # pyright: ignore[reportUnknownMemberType]
            batch: MessageBatch = create(requests=requests)  # pyright: ignore[reportArgumentType]
        except anthropic.APIStatusError as exc:
            raise ModelCallError(f"API {exc.status_code}: {exc.message}") from exc
        except anthropic.APIConnectionError as exc:
            raise BatchSubmitUncertainError(f"API connection failed: {exc}") from exc
        return batch.id

    def status(self, batch_id: str) -> BatchStatus:
        with _mapped():
            batch = self._client.messages.batches.retrieve(batch_id)
        return BatchStatus.ENDED if batch.processing_status == "ended" else BatchStatus.IN_PROGRESS

    def results(self, batch_id: str) -> list[BatchResult]:
        with _mapped():
            items = list(self._client.messages.batches.results(batch_id))
        out: list[BatchResult] = []
        for item in items:
            r = item.result
            if r.type == "succeeded":
                out.append(BatchResult(item.custom_id, _raw(r.message), None))
            elif r.type == "errored":
                out.append(BatchResult(item.custom_id, None, f"errored: {r.error.error.message}"))
            else:
                out.append(BatchResult(item.custom_id, None, r.type))
        return out

    def cancel(self, batch_id: str) -> None:
        with suppress(anthropic.APIStatusError), _mapped():  # it may have ended since the poll
            self._client.messages.batches.cancel(batch_id)


@contextmanager
def _mapped() -> Generator[None]:
    """SDK errors as `ModelCallError`, as `AnthropicTransport.send` raises them."""
    try:
        yield
    except anthropic.APIStatusError as exc:
        raise ModelCallError(f"API {exc.status_code}: {exc.message}") from exc
    except anthropic.APIConnectionError as exc:
        raise ModelCallError(f"API connection failed: {exc}") from exc


def _raw(msg: Message) -> RawResponse:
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


class ReplayBatchTransport:
    """A batch answered from recordings: ends at once, every result from its request's file.

    The batch id is a hash of the requests' keys, so a replay is the same every time. A request
    with no recording raises, as live replay does.
    """

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self._batches: dict[str, list[tuple[str, Request]]] = {}

    def submit(self, items: Sequence[tuple[str, Request]]) -> str:
        keys = "".join(request_key(body) for _, body in items)
        batch_id = "msgbatch_replay_" + hashlib.sha256(keys.encode()).hexdigest()[:16]
        self._batches[batch_id] = list(items)
        return batch_id

    def status(self, batch_id: str) -> BatchStatus:
        return BatchStatus.ENDED

    def results(self, batch_id: str) -> list[BatchResult]:
        replay = ReplayTransport(self.folder)
        return [BatchResult(cid, replay.send(body), None) for cid, body in self._batches[batch_id]]

    def cancel(self, batch_id: str) -> None:
        return None


class RecordingBatchTransport:
    """Live, and each succeeded result saved where replay (live or batch) will look for it."""

    def __init__(self, inner: BatchTransport, folder: Path) -> None:
        self.inner = inner
        self.folder = folder
        self._batches: dict[str, dict[str, Request]] = {}

    def submit(self, items: Sequence[tuple[str, Request]]) -> str:
        batch_id = self.inner.submit(items)
        self._batches[batch_id] = dict(items)
        return batch_id

    def status(self, batch_id: str) -> BatchStatus:
        return self.inner.status(batch_id)

    def results(self, batch_id: str) -> list[BatchResult]:
        out = self.inner.results(batch_id)
        bodies = self._batches.get(batch_id, {})
        for r in out:
            if r.response is not None and r.custom_id in bodies:
                write_recording(
                    self.folder, bodies[r.custom_id], r.response,
                    note=f"recorded live in batch {batch_id}",
                )  # fmt: skip
        return out

    def cancel(self, batch_id: str) -> None:
        self.inner.cancel(batch_id)
