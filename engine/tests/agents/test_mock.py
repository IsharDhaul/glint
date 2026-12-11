"""The mock debates are the API's answers for the recorded suites, and regenerate byte for byte."""

# Starlette's TestClient is untyped without the optional httpx2 package.
# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false
from pathlib import Path

import orjson

from glint.agents import live, mock
from glint.contracts.enums import AgentRole, DebateStatus
from glint.contracts.room import Debate, DebateListResponse, DebateResponse


def _recorded(debate: Debate, *, forced: bool) -> None:
    """Ended with no action (WT-64), as recorded under the configured threshold: every turn
    grounded, the last one the analyst's, marked with who made it no action."""
    assert debate.status is DebateStatus.NO_ACTION and debate.decision is None
    assert all(t.grounded and not t.withheld and t.output is not None for t in debate.turns)
    last = debate.turns[-1]
    assert last.agent is AgentRole.ANALYST
    assert last.no_action is not None and last.no_action.forced is forced
    assert all(t.no_action is None for t in debate.turns[:-1])
    assert all(c.passed for c in debate.checks)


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
    _recorded(synthetic, forced=False)  # the analyst's own answer: the figures conflict
    assert synthetic.ticker.startswith("SYN") and len(synthetic.turns) == 1
    assert listed.debates[0].status is DebateStatus.NO_ACTION

    # The other: the first live debate replayed on its frozen world, served by id, not listed.
    # The threshold applies to its first proposal only (decided 2026-12-11), so its revision
    # goes on to the PM and it waits for a decision; the turns carry the typed decision fields.
    (replayed,) = (r for k, r in served.items() if k != synthetic.id)
    assert replayed.debate.status is DebateStatus.AWAITING_DECISION
    assert all(t.grounded and t.no_action is None for t in replayed.debate.turns)
    assert [t.agent for t in replayed.debate.turns] == [AgentRole.ANALYST, AgentRole.RISK,
                                                        AgentRole.ANALYST, AgentRole.PM]  # fmt: skip
    first = replayed.debate.turns[0]
    assert first.p_thesis is not None and first.kill_criteria and first.key_unknowns is not None
    world = live.load_world()
    assert replayed.debate.ticker == world.ticker
    assert replayed.build_id == world.build_id
    assert replayed.debate.proposal.report_id == world.report.id
    assert replayed.debate.report_build_id == world.report.build_id
    assert replayed.debate.order is None  # nothing is ordered until a decision

    # The decided one (CONTRACT after WT-54): the live debate approved through the engine, so
    # its order and fill session are the paper broker's, and its build is its report's.
    (approved,) = (DebateResponse.model_validate(v) for v in body["decided"].values())
    d = approved.debate
    assert d.status is DebateStatus.DECIDED and d.decision is not None
    assert d.decision.actor == mock.DECIDED_ACTOR and d.decision.reason == mock.DECIDED_REASON
    assert d.decision.reason.startswith("Illustrative")  # principle 13: not a person's decision
    assert d.order is not None and d.order.fill_session > world.session  # after the decision
    assert d.order.fill_session == world.prices().next_session(world.session)  # the broker's rule
    assert d.report_build_id == world.report.build_id
    assert all(k not in body["debate"] for k in body["decided"])  # served by id, not listed


def test_the_committed_decided_debate_is_the_exports(tmp_path: Path) -> None:
    """web/mocks/room.json keeps the prompt-2 debates (restored after `glint fixtures synthetic`
    until WT-69), but its decided debate is exactly what the export writes."""
    mock.export_mocks(tmp_path)
    made = orjson.loads((tmp_path / mock.MOCK_FILE).read_bytes())["decided"]
    committed = Path(__file__).resolve().parents[3] / "web" / "mocks" / mock.MOCK_FILE
    assert orjson.loads(committed.read_bytes())["decided"] == made
