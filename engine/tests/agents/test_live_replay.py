"""The first live debate, replayed (WT-54 "Done when": the live debate recorded and replayed).

`glint.agents.live` rebuilds what the live ADBE debate read, from the fixture
`tests/fixtures/llm/agents_live_world.json`, and `glint llm record glint.agents.live:run` recorded
one debate on it into `tests/fixtures/llm/agents_live_run/`. A missing recording fails the test.
"""

import json
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

import pytest

from glint.agents import live
from glint.agents.debate import decide, terms
from glint.agents.roles import request_role
from glint.contracts.config import load_agents
from glint.contracts.enums import (
    AgentRole,
    DebateStatus,
    DecisionOutcome,
    KillCriterionKind,
    LedgerEventType,
    LimitStage,
    NoActionReason,
)
from glint.fund import ledger
from glint.llm import format as fmt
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
    (plus the role, which the shared prompt reads, and the no-action reasons WT-64 lets the
    analyst choose from): same book, mandate, limits and history."""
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
    # WT-64 added the no-action reasons to what the analyst may choose from; nothing else differs.
    assert set(sent["allowed"].pop("no_action_reasons")) == {r.value for r in NoActionReason}
    assert sent == world.first_turn_inputs
    assert world.ticker == "ADBE"


def _replay(tmp_path: Path) -> Gateway:
    return Gateway(
        gateway_config(tmp_path), ReplayTransport(recordings_dir(live.SUITE)),
        UserDatabase(tmp_path / "real.sqlite"), clock=lambda: NOW,
    )  # fmt: skip


def test_recorded_live_debate_reaches_the_pm_under_the_configured_threshold(
    tmp_path: Path,
) -> None:
    """The recorded analyst proposes at the threshold (0.55, not below it), the risk manager
    questions its probability and accepts 4.0%, and the analyst revises to 4.0% at 0.52. The
    threshold applies to the first proposal only (decided 2026-12-11, WT-64's option 3), so the
    revision goes on to the PM and the debate waits for your decision. Under WT-64's first rule
    code ended it at the revision."""
    floor = load_agents().abstain.min_p_thesis
    assert floor is not None
    with live.live_world(_replay(tmp_path), tmp_path / "world") as (world, room):
        rec = live.debate(world, room, "replay")
        owner = room.owner_id
        with closing(room.connect()) as con:
            [fund_id] = [r[0] for r in con.execute("SELECT id FROM funds")]
            events = ledger.events(con, owner, fund_id)
    assert rec.status is DebateStatus.AWAITING_DECISION, rec.status
    assert [t.turn.agent for t in rec.turns] == [AgentRole.ANALYST, AgentRole.RISK,
                                                 AgentRole.ANALYST, AgentRole.PM]  # fmt: skip
    assert all(t.turn.grounded and not t.turn.withheld for t in rec.turns)
    assert all(t.turn.prompt_version.startswith("3+rules.") for t in rec.turns)
    assert all(t.turn.no_action is None for t in rec.turns)
    first, _risk, revised, _pm = rec.turns

    # The first proposal carries every decision field, and its probability is not below the
    # threshold, so it went on to the limit checker and the risk manager.
    p1 = first.turn
    assert p1.p_thesis == floor == 0.55
    assert first.inputs["abstain"] == {"min_p_thesis": floor}
    assert p1.upside is not None and p1.upside > 0
    assert p1.downside is not None and -1 < p1.downside < 0
    assert p1.kill_criteria and 1 <= len(p1.kill_criteria) <= 3
    kinds = {k.kind for k in p1.kill_criteria}
    assert kinds == {KillCriterionKind.EXIT_TRIGGER, KillCriterionKind.FILING_CONDITION}
    assert p1.key_unknowns is not None and len(p1.key_unknowns) <= 3

    # The revision: 4.0% at 0.52, below the threshold but not compared with it.
    p2 = revised.turn
    assert p2.p_thesis is not None and p2.p_thesis == 0.52 < floor
    assert p2.output is not None and p2.output["action"] == "buy"
    assert p2.output["size"] == pytest.approx(0.04)
    assert revised.inputs["abstain"] == {"min_p_thesis": None}
    assert [c.check.stage for c in rec.checks] == [LimitStage.PROPOSAL, LimitStage.REVISION]
    assert all(c.check.passed for c in rec.checks)

    # It waits for you; nothing has been ordered, and no NO_ACTION event was written.
    t = terms(rec)
    assert t.pm_size is not None and 0 < t.pm_size <= t.checked == pytest.approx(0.04)
    assert rec.decision is None
    assert not [e for e in events if e.event_type is LedgerEventType.NO_ACTION]
    assert not [e for e in events if e.event_type is LedgerEventType.ORDER]


def test_the_same_recordings_reach_a_decision_with_the_rule_off(tmp_path: Path) -> None:
    """Nothing in a request names the threshold, so the same answers replay with the rule off:
    the debate goes on to the PM, awaits a decision, and an approval places a paper order."""
    with live.live_world(_replay(tmp_path), tmp_path / "world") as (world, room):
        rec = live.debate(world, room, "replay", abstain=False)
        assert rec.status is DebateStatus.AWAITING_DECISION, rec.status
        agents = [t.turn.agent for t in rec.turns]
        assert agents[0] is AgentRole.ANALYST and agents[-1] is AgentRole.PM
        assert all(t.turn.grounded and not t.turn.withheld for t in rec.turns)
        assert all(t.turn.no_action is None for t in rec.turns)
        t = terms(rec)
        assert t.pm_size is not None and 0 < t.pm_size <= t.checked

        # The risk manager and the PM were shown the analyst's choices as the page shows them.
        risk_inputs = rec.turns[1].inputs["inputs"]["proposal"]
        first = rec.turns[0].turn
        assert first.p_thesis is not None and first.upside is not None
        assert risk_inputs["p_thesis"] == fmt.format_frac(first.p_thesis)
        assert risk_inputs["upside"] == fmt.format_frac(first.upside)
        assert "the analyst's choices, not facts" in risk_inputs["the_analysts_choices"]
        assert len(risk_inputs["kill_criteria"]) == len(first.kill_criteria or [])

        done = decide(room, rec.proposal.id, DecisionOutcome.APPROVE, reason="Agreed")
        assert done.status is DebateStatus.DECIDED and done.decision is not None
        assert done.decision.decision.size == pytest.approx(t.pm_size)
        assert done.checks[-1].check.stage is LimitStage.DECISION
        with closing(room.connect()) as con:
            [fund_id] = [r[0] for r in con.execute("SELECT id FROM funds")]
            events = ledger.events(con, room.owner_id, fund_id)
        orders = [e for e in events if e.event_type is LedgerEventType.ORDER]
        assert len(orders) == 1 and orders[0].payload["ticker"] == world.ticker
        assert not [e for e in events if e.event_type is LedgerEventType.NO_ACTION]
