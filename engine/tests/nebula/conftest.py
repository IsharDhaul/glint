"""Fixtures for Nebula's chat: the two worlds (built once a session, copied per test), a chat
over one, and a stand-in for the model that plays scripted rounds. Nothing reaches a network."""

import json
import shutil
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from glint.contracts.config import LlmChat, load_llm
from glint.contracts.enums import LlmMode
from glint.llm.client import Gateway
from glint.llm.config import GatewayConfig
from glint.llm.transport import BlockResponse, RawResponse, Request, Usage
from glint.nebula.loop import Chat
from glint.nebula.tools import ToolContext
from glint.nebula.world import World, frozen_world, open_frozen, open_synthetic, synthetic_world
from tests.conftest import make_settings

SONNET = "claude-sonnet-5-5"


@pytest.fixture(scope="session")
def synthetic_base(tmp_path_factory: pytest.TempPathFactory) -> Path:
    folder = tmp_path_factory.mktemp("nebula-synthetic")
    synthetic_world(folder).close()
    return folder


@pytest.fixture(scope="session")
def frozen_base(tmp_path_factory: pytest.TempPathFactory) -> Path:
    folder = tmp_path_factory.mktemp("nebula-frozen")
    frozen_world(folder).close()
    return folder


@pytest.fixture
def synthetic(synthetic_base: Path, tmp_path: Path) -> Iterator[World]:
    """The synthetic world, in this test's own folder: its user database may be written."""
    shutil.copytree(synthetic_base, tmp_path / "world")
    world = open_synthetic(tmp_path / "world")
    yield world
    world.close()


@pytest.fixture
def frozen(frozen_base: Path, tmp_path: Path) -> Iterator[World]:
    """The frozen Adobe world, in this test's own folder."""
    shutil.copytree(frozen_base, tmp_path / "world")
    world = open_frozen(tmp_path / "world")
    yield world
    world.close()


def context(world: World) -> ToolContext:
    ctx = ToolContext(
        build=world.build,
        user_db_path=world.user_db.path,
        owner_id=world.user_db.ensure().id,
        paths=world.paths,
    )
    if world.filing_reader is not None:
        ctx.filing_reader = world.filing_reader
    return ctx


def gateway_config(tmp_path: Path, **changes: Any) -> GatewayConfig:
    settings = make_settings(
        db_dir=tmp_path / "data",
        raw_dir=tmp_path / "raw",
        llm_cache_dir=tmp_path / "llm-cache",
        llm_mode=LlmMode.REPLAY.value,
    )
    return replace(GatewayConfig.resolve(settings, load_llm()), **changes)


class Scripted:
    """A transport that answers each round from a script, in order, and keeps what was sent."""

    def __init__(self, rounds: list[BlockResponse]) -> None:
        self.rounds = list(rounds)
        self.sent: list[Request] = []

    def send(self, request: Request) -> RawResponse:
        raise AssertionError("a chat round goes through send_blocks")

    def send_blocks(self, request: Request) -> BlockResponse:
        self.sent.append(json.loads(json.dumps(request)))
        if not self.rounds:
            raise AssertionError("the loop asked for a round the script doesn't have")
        return self.rounds.pop(0)


USAGE = Usage(input_tokens=1200, output_tokens=300)


def calls(*uses: tuple[str, str, dict[str, Any]], thinking: bool = True) -> BlockResponse:
    """A round that stops to call tools: (call id, tool, input) for each call."""
    blocks: list[dict[str, Any]] = []
    if thinking:
        blocks.append({"type": "thinking", "thinking": "", "signature": f"sig-{uses[0][0]}"})
    blocks += [
        {"type": "tool_use", "id": i, "name": name, "input": raw, "caller": {"type": "direct"}}
        for i, name, raw in uses
    ]
    return BlockResponse(model=SONNET, blocks=blocks, stop_reason="tool_use", usage=USAGE)


def answers(text: str, **fields: Any) -> BlockResponse:
    """A round that ends the turn with the answer's JSON."""
    body = {
        "notes": "What the tools printed, and what is missing.",
        "text": text,
        "cites": [],
        "choices": [],
        "unknowns": ["Nothing beyond what the tools printed."],
        "questions": ["What would change this?"],
        "actions": [],
        **fields,
    }
    blocks = [{"type": "text", "text": json.dumps(body, ensure_ascii=False)}]
    return BlockResponse(model=SONNET, blocks=blocks, stop_reason="end_turn", usage=USAGE)


def chat_over(
    world: World, tmp_path: Path, rounds: list[BlockResponse] | None, **changes: Any
) -> tuple[Chat, Scripted | None]:
    """A chat over a world whose model is the script (None: no model is reachable). `changes`
    go to the gateway's config (`run_budget_usd=…`) or, by name, to the chat's (`LlmChat`)."""
    chat_fields = {k: changes.pop(k) for k in list(changes) if k in LlmChat.model_fields}
    transport = Scripted(rounds) if rounds is not None else None
    gateway = Gateway(gateway_config(tmp_path, **changes), transport, world.user_db)
    cfg = load_llm().chat
    assert cfg is not None
    chat = Chat(
        user_db=world.user_db,
        gateway=gateway,
        build=world.build,
        paths=world.paths,
        cfg=cfg.model_copy(update=chat_fields),
        filing_reader=world.filing_reader,
    )
    return chat, transport
