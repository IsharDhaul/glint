"""The spend ladder (WT-68 step 4): each step on a simulated month to date."""

import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

import pytest

from glint.contracts.config import load_llm
from glint.contracts.enums import LadderStep, LlmSurface, ModelRole
from glint.llm.cli import ladder_lines
from glint.llm.client import Completion, Gateway, PlainReason
from glint.llm.config import GatewayConfig
from glint.llm.ladder import Thresholds, Work, allows, check, holds_this_month, ladder_step
from glint.llm.transport import ReplayTransport
from glint.user.db import UserDatabase
from tests.llm.conftest import NOW, PROMPT, PURPOSE, Note, Planter
from tests.llm.test_budget import INPUTS, Spy, spend

GOOD = '{"note": "Revenue was $1.24B.", "conviction": 0.6}'
T = Thresholds(reduce_usd=40.0, essential_usd=48.0)


def test_config_sets_the_thresholds() -> None:
    # 80% and 96% of the monthly budget, as WT-68's 40 and 48 were of 50.
    ladder = load_llm().ladder
    assert (ladder.reduce_usd, ladder.essential_usd) == (80.0, 96.0)


@pytest.mark.parametrize(
    ("month_usd", "step"),
    [
        (0.0, None),
        (39.99, None),
        (40.0, LadderStep.REDUCE),
        (47.99, LadderStep.REDUCE),
        (48.0, LadderStep.ESSENTIAL),
        (49.99, LadderStep.ESSENTIAL),
    ],
)
def test_the_step_follows_month_to_date(month_usd: float, step: LadderStep | None) -> None:
    assert ladder_step(month_usd, T) is step


def test_no_thresholds_means_no_steps() -> None:
    assert ladder_step(49.99, Thresholds(None, None)) is None


def test_what_runs_at_each_step() -> None:
    runs = {step: {w for w in Work if allows(w, step)} for step in (None, *LadderStep)}
    assert runs[None] == set(Work)
    assert runs[LadderStep.REDUCE] == {Work.REQUESTED, Work.SCHEDULED, Work.REVIEW_TRIGGERED}
    assert runs[LadderStep.ESSENTIAL] == {Work.REQUESTED}


def test_a_hold_says_what_it_saw() -> None:
    held = check(Work.REFLECTION, 41.5, T)
    assert held is not None and held.step is LadderStep.REDUCE
    assert (held.month_usd, held.threshold_usd) == (41.5, 40.0)
    assert "$41.50" in held.message and "$40.00" in held.message
    assert check(Work.REQUESTED, 49.99, T) is None


# --- through the gateway -------------------------------------------------------------------------


def ask(gateway: Gateway, work: Work) -> Completion[Note]:
    return gateway.complete(
        purpose=PURPOSE,
        prompt=PROMPT,
        inputs=INPUTS,
        schema=Note,
        model_role=ModelRole.REASONING,
        surface=LlmSurface.FUND,
        work=work,
        run_id="nightly",
    )


def events(db: UserDatabase) -> list[sqlite3.Row]:
    with closing(db.connect()) as con:
        return con.execute("SELECT * FROM llm_ladder_events ORDER BY created_at").fetchall()


@pytest.fixture
def spy(recordings: Path, plant: Planter) -> Spy:
    plant(GOOD, inputs=INPUTS)
    return Spy(ReplayTransport(recordings))


def test_below_the_ladder_every_kind_of_work_is_sent(
    cfg: GatewayConfig, user_db: UserDatabase, spy: Spy
) -> None:
    spend(user_db, 39.0)
    gw = Gateway(cfg, spy, user_db, clock=lambda: NOW)
    assert all(ask(gw, w).ok for w in Work)
    assert len(spy.sent) == len(Work) and events(user_db) == []


def test_at_reduce_reviews_without_a_trigger_and_the_reflection_stop(
    cfg: GatewayConfig, user_db: UserDatabase, spy: Spy
) -> None:
    spend(user_db, 80.0)
    gw = Gateway(cfg, spy, user_db, clock=lambda: NOW)
    for w in (Work.REVIEW, Work.REFLECTION):
        result = ask(gw, w)
        assert result.plain_reason is PlainReason.SPEND_LADDER and result.call_id is None
    assert spy.sent == []
    for w in (Work.REVIEW_TRIGGERED, Work.SCHEDULED, Work.REQUESTED):
        assert ask(gw, w).ok
    rows = events(user_db)
    assert [(r["step"], r["purpose"], r["run_id"]) for r in rows] == [
        ("reduce", PURPOSE, "nightly"),
        ("reduce", PURPOSE, "nightly"),
    ]
    assert rows[0]["spent_usd"] == 80.0 and rows[0]["threshold_usd"] == 80.0
    assert rows[0]["month"] == "2026-12-01"


def test_at_essential_only_work_a_person_started_runs(
    cfg: GatewayConfig, user_db: UserDatabase, spy: Spy
) -> None:
    spend(user_db, 60.0)
    spend(user_db, 36.5)  # $96.50 this month
    gw = Gateway(cfg, spy, user_db, clock=lambda: NOW)
    held = [w for w in Work if ask(gw, w).plain_reason is PlainReason.SPEND_LADDER]
    assert set(held) == set(Work) - {Work.REQUESTED}
    assert len(spy.sent) == 1  # the requested call
    assert {r["step"] for r in events(user_db)} == {"essential"}
    with closing(user_db.connect()) as con:
        counts = holds_this_month(con, user_db.ensure().id, NOW)
    assert counts == [("essential", PURPOSE, 4)]


def test_last_months_spend_doesnt_count(
    cfg: GatewayConfig, user_db: UserDatabase, spy: Spy
) -> None:
    spend(user_db, 99.0, at=datetime(2026, 11, 30, 23, 0, tzinfo=UTC))
    gw = Gateway(cfg, spy, user_db, clock=lambda: NOW)
    assert ask(gw, Work.REFLECTION).ok


def test_a_caller_can_skip_a_whole_unit_before_building_a_prompt(
    cfg: GatewayConfig, user_db: UserDatabase
) -> None:
    spend(user_db, 90.0)
    gw = Gateway(cfg, None, user_db, clock=lambda: NOW)
    held = gw.hold(Work.REFLECTION, purpose="reflection", ref_kind="fund", ref_id="f1")
    assert held is not None and held.step is LadderStep.REDUCE
    assert gw.hold(Work.REQUESTED, purpose="agent_pm") is None
    (row,) = events(user_db)
    assert (row["purpose"], row["ref_kind"], row["ref_id"]) == ("reflection", "fund", "f1")


def test_held_events_are_insert_only(cfg: GatewayConfig, user_db: UserDatabase) -> None:
    spend(user_db, 90.0)
    Gateway(cfg, None, user_db, clock=lambda: NOW).hold(Work.REVIEW)
    with closing(user_db.connect()) as con, pytest.raises(sqlite3.DatabaseError):
        con.execute("DELETE FROM llm_ladder_events")


def test_the_caps_still_apply_to_requested_work(
    cfg: GatewayConfig, user_db: UserDatabase, spy: Spy
) -> None:
    spend(user_db, 99.9999)
    gw = Gateway(cfg, spy, user_db, clock=lambda: NOW)
    assert ask(gw, Work.REQUESTED).plain_reason is PlainReason.MONTHLY_BUDGET


def test_usage_shows_the_step_and_what_it_held_back() -> None:
    assert ladder_lines(12.0, T, []) == [
        "spend ladder: below every step (reduce at $40.00, essential at $48.00)"
    ]
    lines = ladder_lines(41.0, T, [("reduce", "reflection", 1), ("reduce", "agent_analyst", 3)])
    assert lines[0].startswith("spend ladder: at the reduce step")
    assert lines[1:] == [
        "  reduce: held back 1 × reflection",
        "  reduce: held back 3 × agent_analyst",
    ]
    assert ladder_lines(1.0, Thresholds(None, None), []) == ["spend ladder: no steps set"]
