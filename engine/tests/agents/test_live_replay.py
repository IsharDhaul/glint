"""The first live debate, replayed (WT-54 "Done when": the live debate recorded and replayed).

`glint.agents.live` rebuilds what the live ADBE debate read, from the fixture
`tests/fixtures/llm/agents_live_world.json`, and `glint llm record glint.agents.live:run` recorded
one debate on it into `tests/fixtures/llm/agents_live_run/`. A missing recording fails the test.
"""

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

import pytest

from glint.agents import live
from glint.agents.debate import terms
from glint.agents.roles import request_role
from glint.contracts.enums import AgentRole, DebateStatus, LimitStage
from glint.llm.client import Gateway
from glint.llm.gateway import recordings_dir
from glint.llm.transport import RawResponse, ReplayTransport, Request
from glint.user.db import UserDatabase
from tests.agents.conftest import gateway_config

NOW = datetime(2026, 12, 7, 23, 0, tzinfo=UTC)


class _FirstRequest:
    """Keeps the first request and answers nothing, so the debate stops there."""

    def __init__(self) -> None:
        self.sent: list[Request] = []

    def send(self, request: Request) -> RawResponse:
        self.sent.append(request)
        raise RuntimeError("only the first request is wanted")


def _inputs(request: Request) -> dict[str, Any]:
    block = cast("list[dict[str, Any]]", request["messages"][0]["content"])[-1]["text"]
    body = str(block).removeprefix("<inputs>\n").removesuffix("\n</inputs>")
    return cast("dict[str, Any]", json.loads(body))


def test_the_world_is_the_live_debates(tmp_path: Path) -> None:
    """The suite's first request carries exactly the inputs the live debate's first turn stored
    (plus the role, which the shared prompt reads): same book, mandate, limits and history."""
    world = live.load_world()
    cap = _FirstRequest()
    gateway = Gateway(gateway_config(tmp_path), cap, UserDatabase(tmp_path / "gw.sqlite"))
    with (
        live.live_world(gateway, tmp_path / "world", world=world) as (w, _room),
        pytest.raises(RuntimeError, match="only the first request"),
    ):
        live.debate(w, _room, "inputs")
    [first] = cap.sent
    assert request_role(first) is AgentRole.ANALYST
    sent = _inputs(first)
    assert sent.pop("role") == "analyst"
    assert sent == world.first_turn_inputs
    assert world.ticker == "ADBE"


def test_recorded_live_debate_replays(tmp_path: Path) -> None:
    gateway = Gateway(
        gateway_config(tmp_path), ReplayTransport(recordings_dir(live.SUITE)),
        UserDatabase(tmp_path / "real.sqlite"), clock=lambda: NOW,
    )  # fmt: skip
    with live.live_world(gateway, tmp_path / "world") as (world, room):
        rec = live.debate(world, room, "replay")
    assert rec.status is DebateStatus.AWAITING_DECISION, rec.status
    agents = [t.turn.agent for t in rec.turns]
    assert agents[0] is AgentRole.ANALYST and agents[-1] is AgentRole.PM
    assert all(t.turn.grounded and not t.turn.withheld for t in rec.turns)
    assert all(t.turn.prompt_version.startswith("2+rules.") for t in rec.turns)
    assert rec.checks[0].check.stage is LimitStage.PROPOSAL and rec.checks[0].check.passed
    t = terms(rec)
    assert t.pm_size is not None and 0 < t.pm_size <= t.checked
