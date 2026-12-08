"""End to end on recorded answers (WT-33 "Done when"): proposal, the limit checker resizing the
trade, approval, the fill at the next close, and a ledger naming every turn.

The recordings in `tests/fixtures/llm/agents_suite_run/` were made live by
`glint llm record glint.agents.suite:run`; `suite.debate` here sends exactly those requests. A
missing recording fails the test (replay mode never reaches the API).
"""

from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

import pytest

from glint.agents import suite
from glint.agents.debate import decide, terms
from glint.contracts.enums import (
    AgentRole,
    DebateStatus,
    DecisionOutcome,
    LedgerEventType,
    LimitStage,
)
from glint.fund import engine, ledger
from glint.fund import mandate as mandates
from glint.fund.audit import audit
from glint.llm.client import Gateway
from glint.llm.gateway import recordings_dir
from glint.llm.transport import ReplayTransport
from glint.user.db import UserDatabase
from tests.agents.conftest import gateway_config

NOW = datetime(2026, 12, 5, 12, 0, tzinfo=UTC)


def test_recorded_debate_resize_approve_fill_and_ledger(tmp_path: Path) -> None:
    real = UserDatabase(tmp_path / "real.sqlite")
    gateway = Gateway(
        gateway_config(tmp_path), ReplayTransport(recordings_dir(suite.SUITE)), real,
        clock=lambda: NOW,
    )  # fmt: skip
    with suite.suite_world(gateway, tmp_path / "world") as world:
        rec = suite.debate(world, "replay")
        assert rec.status is DebateStatus.AWAITING_DECISION
        agents = [t.turn.agent for t in rec.turns]
        assert agents[0] is AgentRole.ANALYST and agents[-1] is AgentRole.PM
        assert all(t.turn.grounded for t in rec.turns)
        t = terms(rec)
        assert t.pm_size is not None and t.current < t.pm_size <= t.checked

        # The mandate tightens before you decide: the final check cuts the size (principle 11).
        owner = world.user_db.ensure().id
        with closing(world.user_db.connect()) as con:
            m = mandates.current_mandate(con, owner, world.fund_id)
            cap = t.pm_size / 2
            mandates.new_version(
                con, owner, world.fund_id, m.limits.model_copy(update={"single_name_max": cap})
            )
        done = decide(world.room, rec.proposal.id, DecisionOutcome.APPROVE, reason="Agreed")
        assert done.decision is not None
        d = done.decision.decision
        assert d.outcome is DecisionOutcome.RESIZE
        assert d.size is not None and d.size <= cap + 1e-9
        assert done.checks[-1].check.stage is LimitStage.DECISION
        assert not done.checks[-1].check.passed

        # The order fills at the last session's close.
        with closing(world.user_db.connect()) as con:
            engine.advance(con, owner, world.fund_id, world.prices, world.prices.calendar[-1])
            events = ledger.events(con, owner, world.fund_id)
            assert audit(con, owner, world.fund_id, world.prices).ok
        fills = [e for e in events if e.event_type is LedgerEventType.FILL]
        mine = [e for e in fills if e.payload.get("ticker") == world.ticker]
        assert len(mine) == 1 and mine[0].session == world.prices.calendar[-1]

        # The ledger names every turn with its model, prompt version and inputs (principle 12).
        decision = next(e for e in events if e.event_type is LedgerEventType.DECISION)
        logged = decision.payload["turns"]
        assert [x["agent"] for x in logged] == [a.value for a in agents]
        for x in logged:
            assert x["model"] == "claude-sonnet-5-5"
            assert x["prompt_version"].startswith("2+rules.")
            assert x["grounded"] is True and x["llm_call_id"]
            assert x["build_id"] == world.prices.build_id
        with closing(world.user_db.connect()) as con:
            spent = sum(float(r[0]) for r in con.execute("SELECT cost_usd FROM llm_calls"))
        assert decision.payload["cost_usd"] == pytest.approx(spent)
        assert decision.payload["cost_usd"] > 0
