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


def test_recorded_live_debate_is_no_action_under_the_configured_threshold(tmp_path: Path) -> None:
    """The recorded analyst proposes at the threshold, the risk manager questions its
    probability, and its revision comes in below the threshold: code ends the debate (N3)."""
    floor = load_agents().abstain.min_p_thesis
    assert floor is not None
    with live.live_world(_replay(tmp_path), tmp_path / "world") as (world, room):
        rec = live.debate(world, room, "replay")
        owner = room.owner_id
        with closing(room.connect()) as con:
            [fund_id] = [r[0] for r in con.execute("SELECT id FROM funds")]
            events = ledger.events(con, owner, fund_id)
    assert rec.status is DebateStatus.NO_ACTION, rec.status
    assert [t.turn.agent for t in rec.turns] == [AgentRole.ANALYST, AgentRole.RISK,
                                                 AgentRole.ANALYST]  # fmt: skip
    assert all(t.turn.grounded and not t.turn.withheld for t in rec.turns)
    assert all(t.turn.prompt_version.startswith("3+rules.") for t in rec.turns)
    first, _risk, revised = (t.turn for t in rec.turns)

    # The first proposal carries every decision field, and its probability is not below the
    # threshold, so it went on to the limit checker and the risk manager.
    assert first.p_thesis is not None and first.p_thesis >= floor and first.no_action is None
    assert first.upside is not None and first.upside > 0
    assert first.downside is not None and -1 < first.downside < 0
    assert first.kill_criteria and 1 <= len(first.kill_criteria) <= 3
    kinds = {k.kind for k in first.kill_criteria}
    assert kinds == {KillCriterionKind.EXIT_TRIGGER, KillCriterionKind.FILING_CONDITION}
    assert first.key_unknowns is not None and len(first.key_unknowns) <= 3
    assert rec.checks[0].check.stage is LimitStage.PROPOSAL and rec.checks[0].check.passed

    # The revision's own answer is kept whole; code, not the model, made it no action.
    assert revised.p_thesis is not None and revised.p_thesis < floor
    assert revised.output is not None and revised.output["action"] == "buy"
    na = revised.no_action
    assert na is not None and na.forced and na.reason is NoActionReason.LOW_PROBABILITY
    assert na.min_p_thesis == floor
    assert len(rec.checks) == 1 and rec.decision is None  # no check on the revision, no PM
    [logged] = [e for e in events if e.event_type is LedgerEventType.NO_ACTION]
    assert logged.payload["forced"] is True and logged.payload["p_thesis"] == revised.p_thesis
    assert [x["agent"] for x in logged.payload["turns"]] == ["analyst", "risk", "analyst"]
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
