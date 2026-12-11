"""Gateway fixtures: a replay gateway over a temporary recordings folder, and planted answers
(for `complete`) and planted rounds (for `converse`).

A "planted" recording is hand-written: the answer a test needs the model to give (a good one, or
one with an invented number), stored under the exact request the gateway will send. Real
recordings come from `glint llm record <suite>` and say "recorded live" in their note.
"""

from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from pydantic import BaseModel

from glint.contracts.config import load_llm
from glint.contracts.enums import ChatEffort, LlmMode, ModelRole
from glint.llm.chat import CHAT_PURPOSE, ToolSpec, build_chat_request
from glint.llm.client import Gateway, build_request
from glint.llm.config import GatewayConfig
from glint.llm.prompts import Prompt
from glint.llm.transport import (
    BlockResponse,
    RawResponse,
    ReplayTransport,
    Usage,
    write_recording,
)
from glint.user.db import UserDatabase
from tests.conftest import make_settings

NOW = datetime(2026, 12, 4, 12, 0, tzinfo=UTC)
PURPOSE = "test_note"
PROMPT = Prompt(name="test_note", version="1", system="Write one note about the inputs.")


class Note(BaseModel):
    """A tiny answer shape: prose plus one structured number the model chose."""

    note: str
    conviction: float


def gateway_config(
    tmp_path: Path, *, mode: LlmMode = LlmMode.REPLAY, **changes: Any
) -> GatewayConfig:
    llm = load_llm()
    llm = llm.model_copy(update={"max_tokens": {**llm.max_tokens, PURPOSE: 400}})
    settings = make_settings(
        db_dir=tmp_path / "data",
        raw_dir=tmp_path / "raw",
        llm_cache_dir=tmp_path / "llm-cache",
        llm_mode=mode.value,
    )
    return replace(GatewayConfig.resolve(settings, llm), **changes)


@pytest.fixture
def recordings(tmp_path: Path) -> Path:
    folder = tmp_path / "recordings"
    folder.mkdir()
    return folder


@pytest.fixture
def cfg(tmp_path: Path) -> GatewayConfig:
    return gateway_config(tmp_path)


@pytest.fixture
def user_db(tmp_path: Path) -> UserDatabase:
    db = UserDatabase(tmp_path / "data" / "user.sqlite")
    db.ensure()
    return db


@pytest.fixture
def gateway(cfg: GatewayConfig, recordings: Path, user_db: UserDatabase) -> Gateway:
    return Gateway(cfg, ReplayTransport(recordings), user_db, clock=lambda: NOW)


Planter = Callable[..., Path]
DEFAULT_USAGE = Usage(1_000, 100)


@pytest.fixture
def plant(cfg: GatewayConfig, recordings: Path) -> Planter:
    """plant(answer_text, inputs=..., retry_of=(previous_text, reasons), ...) → recording path."""

    def _plant(
        text: str,
        *,
        inputs: dict[str, Any],
        context: dict[str, Any] | None = None,
        retry_of: tuple[str, str] | None = None,
        stop_reason: str = "end_turn",
        usage: Usage = DEFAULT_USAGE,
        schema: type[BaseModel] = Note,
        prompt: Prompt = PROMPT,
        purpose: str = PURPOSE,
        role: ModelRole = ModelRole.REASONING,
    ) -> Path:
        request = build_request(
            model=cfg.model_for(role, purpose),
            prompt=prompt,
            inputs=inputs,
            context=context,
            schema=schema,
            max_tokens=cfg.max_tokens[purpose],
            retry_feedback=retry_of,
        )
        response = RawResponse(
            model=request["model"], text=text, stop_reason=stop_reason, usage=usage
        )
        return write_recording(recordings, request, response, note="planted by a test")

    return _plant


# --- a conversation (WT-70): a prompt, two tools, an answer shape, and planted rounds ------------

SONNET = "claude-sonnet-5-5"
HAIKU = "claude-haiku-5-5"
CHAT_PROMPT = Prompt(name="test_chat", version="1", system="Answer from the tools, in JSON.")


class SnapshotInput(BaseModel):
    ticker: str


class HistoryInput(BaseModel):
    company_id: str
    metric: str


class Answer(BaseModel):
    answer: str


# Deliberately not in name order: the request sorts them.
TOOLS = [
    ToolSpec("metric_history", "One metric by fiscal year, for a company id.", HistoryInput),
    ToolSpec("company_snapshot", "Find a company by ticker; returns its id.", SnapshotInput),
]


def plant_chat_round(
    cfg: GatewayConfig,
    folder: Path,
    blocks: list[dict[str, Any]],
    *,
    messages: list[dict[str, Any]],
    stop_reason: str = "tool_use",
    usage: Usage = DEFAULT_USAGE,
    model: str = SONNET,
    effort: ChatEffort = ChatEffort.MEDIUM,
    refusal_category: str | None = None,
) -> Path:
    """A round the model is to give, stored under the exact request `converse` will send."""
    request = build_chat_request(
        model=model,
        system=CHAT_PROMPT.system,
        messages=messages,
        tools=TOOLS,
        schema=Answer,
        effort=effort,
        max_tokens=cfg.max_tokens[CHAT_PURPOSE],
        ttl=cfg.context_ttl,
    )
    response = BlockResponse(model, blocks, stop_reason, usage, refusal_category)
    return write_recording(folder, request, response, note="planted by a test")


RoundPlanter = Callable[..., Path]


@pytest.fixture
def plant_round(cfg: GatewayConfig, recordings: Path) -> RoundPlanter:
    """plant_round(blocks, messages=..., stop_reason=..., usage=..., model=...) → recording."""

    def _plant(blocks: list[dict[str, Any]], **kwargs: Any) -> Path:
        return plant_chat_round(cfg, recordings, blocks, **kwargs)

    return _plant
