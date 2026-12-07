"""The mock debate is the API's answer for the recorded suite, and regenerates byte for byte."""

# Starlette's TestClient is untyped without the optional httpx2 package.
# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false
from pathlib import Path

import orjson

from glint.agents import mock
from glint.contracts.enums import AgentRole, DebateStatus
from glint.contracts.room import DebateListResponse, DebateResponse


def test_mock_debate_is_deterministic_and_awaits_a_decision(tmp_path: Path) -> None:
    mock.export_mocks(tmp_path / "a")
    mock.export_mocks(tmp_path / "b")
    first = (tmp_path / "a" / mock.MOCK_FILE).read_bytes()
    assert (tmp_path / "b" / mock.MOCK_FILE).read_bytes() == first

    body = orjson.loads(first)
    listed = DebateListResponse.model_validate(body["debates"])
    assert len(listed.debates) == 1
    (only,) = body["debate"].values()
    debate = DebateResponse.model_validate(only).debate
    assert debate.id == listed.debates[0].id
    assert debate.status is DebateStatus.AWAITING_DECISION and debate.decision is None

    # Analyst first, portfolio manager last; every turn passed grounding; a check after each size.
    agents = [t.agent for t in debate.turns]
    assert agents[0] is AgentRole.ANALYST and agents[-1] is AgentRole.PM
    assert all(t.grounded and not t.withheld and t.output is not None for t in debate.turns)
    assert debate.checks and all(c.passed for c in debate.checks)
    assert debate.ticker.startswith("SYN")  # a synthetic company, never a real one
