"""End to end on recorded answers, on the suite's synthetic build (WT-33; no action, WT-64).

The recordings in `tests/fixtures/llm/agents_suite_run/` were made live by
`glint llm record glint.agents.suite:run`; `suite.debate` and `suite.thin_debate` here send
exactly those requests. A missing recording fails the test (replay mode never reaches the API).

Under prompt 3 the recorded analyst answers **no action** on both synthetic companies, each for
a reason it found in the digest itself: the suite company's hand-made filing rows don't agree
with its generated ratios (CONFLICTING_FILINGS), and the thin company has no valuation figure
(MISSING_DATA). The recorded debate that goes on to a decision is the real one
(`test_live_replay.py`); the path from a decision to a fill is tested on planted answers
(`test_debate.py`).
"""

from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

import pytest

from glint.agents import inputs as ins
from glint.agents import suite
from glint.agents.store import DebateRecord
from glint.contracts.enums import AgentRole, DebateStatus, LedgerEventType, NoActionReason
from glint.fund import engine, ledger
from glint.fund.audit import audit
from glint.llm.client import Gateway
from glint.llm.gateway import recordings_dir
from glint.llm.transport import ReplayTransport
from glint.user.db import UserDatabase
from tests.agents.conftest import gateway_config

NOW = datetime(2026, 12, 5, 12, 0, tzinfo=UTC)


def _one_grounded_no_action(rec: DebateRecord, reason: NoActionReason) -> None:
    assert rec.status is DebateStatus.NO_ACTION
    [t] = rec.turns
    assert t.turn.agent is AgentRole.ANALYST and t.turn.grounded and not t.turn.withheld
    assert t.turn.model == "claude-sonnet-5-5" and t.turn.prompt_version.startswith("3+rules.")
    na = t.turn.no_action
    assert na is not None and not na.forced and na.reason is reason  # the analyst's own answer
    assert na.explanation and t.turn.output is not None
    assert t.turn.output["explanation"] == na.explanation
    assert t.turn.key_unknowns  # each says what would change the call
    assert all(u.question and u.resolved_by for u in t.turn.key_unknowns)
    assert not rec.checks and rec.decision is None


def test_recorded_debates_end_with_no_action_and_the_ledger_says_why(tmp_path: Path) -> None:
    real = UserDatabase(tmp_path / "real.sqlite")
    gateway = Gateway(
        gateway_config(tmp_path), ReplayTransport(recordings_dir(suite.SUITE)), real,
        clock=lambda: NOW,
    )  # fmt: skip
    with suite.suite_world(gateway, tmp_path / "world") as world:
        conflicting = suite.debate(world, "replay")
        thin = suite.thin_debate(world, "replay")
        _one_grounded_no_action(conflicting, NoActionReason.CONFLICTING_FILINGS)
        _one_grounded_no_action(thin, NoActionReason.MISSING_DATA)
        assert (conflicting.proposal.ticker, thin.proposal.ticker) == (world.ticker, suite.THIN)

        owner = world.user_db.ensure().id
        with closing(world.user_db.connect()) as con:
            engine.advance(con, owner, world.fund_id, world.prices, world.prices.calendar[-1])
            events = ledger.events(con, owner, world.fund_id)
            assert audit(con, owner, world.fund_id, world.prices).ok
            assert ledger.verify_fund(con, owner, world.fund_id).ok
            spent = sum(float(r[0]) for r in con.execute("SELECT cost_usd FROM llm_calls"))
            history = ins.history(con, owner, world.fund_id, conflicting.proposal.cik)

        # Two NO_ACTION events, each naming its turn with model, prompt version and call
        # (principle 12); no limit check, no decision, and no order for either company.
        logged = [e for e in events if e.event_type is LedgerEventType.NO_ACTION]
        assert [e.payload["ticker"] for e in logged] == [world.ticker, suite.THIN]
        assert [e.payload["reason"] for e in logged] == ["CONFLICTING_FILINGS", "MISSING_DATA"]
        for e, rec in zip(logged, (conflicting, thin), strict=True):
            assert e.payload["forced"] is False and e.payload["p_thesis"] is None
            [turn] = e.payload["turns"]
            assert turn["turn_id"] == rec.turns[0].id == e.ref_id
            assert turn["model"] == "claude-sonnet-5-5"
            assert turn["prompt_version"].startswith("3+rules.")
            assert turn["grounded"] is True and turn["llm_call_id"]
            assert turn["build_id"] == world.prices.build_id
            assert e.payload["cost_usd"] > 0
        assert sum(e.payload["cost_usd"] for e in logged) == pytest.approx(spent)
        kinds = {e.event_type for e in events}
        assert LedgerEventType.DECISION not in kinds and LedgerEventType.LIMIT_CHECK not in kinds
        traded = {e.payload.get("ticker") for e in events if e.event_type is LedgerEventType.ORDER}
        assert traded == {world.holding}  # only the suite's own opening holding

        # The next debate on the company would read the no action: its code, not its words.
        assert [(h["outcome"], h["reason"]) for h in history] == [
            ("no action", "CONFLICTING_FILINGS")
        ]
