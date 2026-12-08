"""The mock debates are the API's answers for the recorded suites, and regenerate byte for byte."""

# Starlette's TestClient is untyped without the optional httpx2 package.
# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false
from pathlib import Path

import orjson

from glint.agents import live, mock
from glint.contracts.enums import AgentRole, DebateStatus
from glint.contracts.room import Debate, DebateListResponse, DebateResponse


def _recorded(debate: Debate) -> None:
    """Awaiting a decision; analyst first, PM last; every turn grounded; a check after each size."""
    assert debate.status is DebateStatus.AWAITING_DECISION and debate.decision is None
    agents = [t.agent for t in debate.turns]
    assert agents[0] is AgentRole.ANALYST and agents[-1] is AgentRole.PM
    assert all(t.grounded and not t.withheld and t.output is not None for t in debate.turns)
    assert debate.checks and all(c.passed for c in debate.checks)


def test_mock_debates_are_deterministic_and_await_a_decision(tmp_path: Path) -> None:
    mock.export_mocks(tmp_path / "a")
    mock.export_mocks(tmp_path / "b")
    first = (tmp_path / "a" / mock.MOCK_FILE).read_bytes()
    assert (tmp_path / "b" / mock.MOCK_FILE).read_bytes() == first

    body = orjson.loads(first)
    listed = DebateListResponse.model_validate(body["debates"])
    assert len(listed.debates) == 1
    served = {k: DebateResponse.model_validate(v) for k, v in body["debate"].items()}
    assert len(served) == 2

    # The listed one: the synthetic suite's debate, a synthetic company, never a real one.
    synthetic = served[listed.debates[0].id].debate
    _recorded(synthetic)
    assert synthetic.ticker.startswith("SYN")

    # The other: the first live debate replayed on its frozen world, served by id, not listed.
    (replayed,) = (r for k, r in served.items() if k != synthetic.id)
    _recorded(replayed.debate)
    world = live.load_world()
    assert replayed.debate.ticker == world.ticker
    assert replayed.build_id == world.build_id
    assert replayed.debate.proposal.report_id == world.report.id
