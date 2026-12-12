"""The live debate on the coherent synthetic company (SYNQ), replayed.

`glint llm record glint.agents.coherent_suite:run` recorded it once, with the abstention rule off,
into `tests/fixtures/llm/agents_coherent_suite_run/` ($0.0615). A missing recording fails the test.

The analyst answered **no action** itself (LOW_PROBABILITY, `p_thesis` 0.48): a quality business
priced at its DCF value, with no edge to trade on. Unlike the agent-room suite's companies, it
didn't stop for missing or conflicting figures: it reasoned from the DCF, the comps, ROIC and
growth, and every figure it cited has a value. The path past the analyst to a fill on SYNQ is
tested on planted answers (`test_coherent_debate.py`).
"""

from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

import pytest

from glint.agents import coherent_suite, suite
from glint.agents import inputs as ins
from glint.agents.store import DebateRecord
from glint.contracts.enums import AgentRole, DebateStatus, LedgerEventType, NoActionReason
from glint.fund import engine, ledger
from glint.fund.audit import audit
from glint.llm.client import Gateway
from glint.llm.gateway import recordings_dir
from glint.llm.transport import ReplayTransport
from glint.research.store import get_digest
from glint.user.db import UserDatabase
from tests.agents.conftest import gateway_config

NOW = datetime(2026, 12, 5, 12, 0, tzinfo=UTC)


def _replay(tmp_path: Path) -> Gateway:
    return Gateway(
        gateway_config(tmp_path),
        ReplayTransport(recordings_dir(coherent_suite.SUITE)),
        UserDatabase(tmp_path / "real.sqlite"),
        clock=lambda: NOW,
    )


def _the_analysts_own_no_action(rec: DebateRecord) -> None:
    assert rec.status is DebateStatus.NO_ACTION
    assert rec.proposal.ticker == coherent_suite.COMPANY
    [t] = rec.turns
    assert t.turn.agent is AgentRole.ANALYST and t.turn.grounded and not t.turn.withheld
    assert t.turn.model == "claude-sonnet-5-5" and t.turn.prompt_version.startswith("3+rules.")
    na = t.turn.no_action
    assert na is not None and not na.forced  # the analyst's answer, not code's
    assert na.reason is NoActionReason.LOW_PROBABILITY
    assert t.turn.p_thesis == pytest.approx(0.48)
    assert t.turn.key_unknowns and all(u.question and u.resolved_by for u in t.turn.key_unknowns)
    assert not rec.checks and rec.decision is None


@pytest.mark.parametrize("abstain", [False, True], ids=["rule off", "configured threshold"])
def test_the_recorded_debate_replays_under_either_threshold(tmp_path: Path, abstain: bool) -> None:
    with suite.suite_world(_replay(tmp_path), tmp_path / "world", coherent_pair=True) as world:
        _the_analysts_own_no_action(coherent_suite.debate(world, "replay", abstain=abstain))


def test_it_reasoned_from_figures_that_all_have_values(tmp_path: Path) -> None:
    """The point of the coherent company: the no action rests on the DCF, the comps and the
    returns, and none of what it cites is missing (the suite company's stopped on
    CONFLICTING_FILINGS, the thin one's on MISSING_DATA)."""
    with suite.suite_world(_replay(tmp_path), tmp_path / "world", coherent_pair=True) as world:
        rec = coherent_suite.debate(world, "replay", abstain=False)
        [t] = rec.turns
        assert t.turn.output is not None
        cited = set(t.turn.output["cited_claims"])
        assert {"dcf.value_per_share", "metric.price", "metric.roic"} <= cited
        assert any(c.startswith("comps.") for c in cited)
        assert rec.proposal.report_id is not None
        with closing(world.room.connect()) as con:
            digest = get_digest(con, world.room.owner_id, rec.proposal.report_id)
        assert digest is not None
        claims = ins.claims_view(digest)
        assert cited <= set(claims)
        assert all(claims[c] is not None for c in cited)


def test_the_ledger_says_why_and_nothing_traded_on_it(tmp_path: Path) -> None:
    with suite.suite_world(_replay(tmp_path), tmp_path / "world", coherent_pair=True) as world:
        rec = coherent_suite.debate(world, "replay")
        owner = world.user_db.ensure().id
        with closing(world.user_db.connect()) as con:
            engine.advance(con, owner, world.fund_id, world.prices, world.prices.calendar[-1])
            events = ledger.events(con, owner, world.fund_id)
            assert audit(con, owner, world.fund_id, world.prices).ok
            assert ledger.verify_fund(con, owner, world.fund_id).ok
            spent = sum(float(r[0]) for r in con.execute("SELECT cost_usd FROM llm_calls"))
            history = ins.history(con, owner, world.fund_id, rec.proposal.cik)

        [e] = [e for e in events if e.event_type is LedgerEventType.NO_ACTION]
        assert e.payload["ticker"] == coherent_suite.COMPANY
        assert e.payload["reason"] == "LOW_PROBABILITY" and e.payload["forced"] is False
        assert e.payload["p_thesis"] == pytest.approx(0.48)
        [turn] = e.payload["turns"]
        assert turn["turn_id"] == rec.turns[0].id == e.ref_id
        assert turn["grounded"] is True and turn["llm_call_id"]
        assert turn["build_id"] == world.prices.build_id
        assert e.payload["cost_usd"] == pytest.approx(spent) and spent > 0
        traded = {e.payload.get("ticker") for e in events if e.event_type is LedgerEventType.ORDER}
        assert traded == {world.holding}  # only the suite's own opening holding
        assert [(h["outcome"], h["reason"]) for h in history] == [("no action", "LOW_PROBABILITY")]
