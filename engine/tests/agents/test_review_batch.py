"""Holding reviews through the batch path (WT-68 step 3), replayed on WT-66's recorded world:
`glint fund review --batch` sends the analysts' review turns as one Message Batch, waits for
it, then runs the reviews. The batched answer is the same recording a live run replays, so the
review comes out the same; only the price (half) and the row's batch id differ. No network."""

from contextlib import closing
from dataclasses import replace
from datetime import UTC, datetime, time
from pathlib import Path

from glint.agents import review_suite as rs
from glint.agents.roles import REVIEW_PURPOSE
from glint.agents.runner import review_run
from glint.contracts.enums import AgentRole, DebateStatus
from glint.llm.client import Gateway
from glint.llm.gateway import recordings_dir
from glint.llm.transport import ReplayBatchTransport, ReplayTransport
from glint.user.db import UserDatabase
from tests.agents.conftest import gateway_config

BEFORE = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)  # 07:00 in New York
AFTER = datetime(2026, 12, 10, 14, 0, tzinfo=UTC)  # 09:00: past the 08:30 deadline


def _replay(tmp_path: Path, now: datetime) -> Gateway:
    cfg = replace(
        gateway_config(tmp_path),
        batch_purposes=(REVIEW_PURPOSE,),
        batch_price_fraction=0.5,
        batch_deadline=time(8, 30),
        batch_poll_seconds=60,
    )
    return Gateway(
        cfg, ReplayTransport(recordings_dir(rs.SUITE)),
        UserDatabase(tmp_path / "real.sqlite"), clock=lambda: now,
    )  # fmt: skip


def _calls(room: rs.Room) -> list[tuple[str, str | None, float, int]]:
    with closing(room.connect()) as con:
        return con.execute(
            "SELECT purpose, batch_id, cost_usd, attempts FROM llm_calls WHERE run_id = 'batch'"
            " ORDER BY created_at"
        ).fetchall()


def test_the_fired_review_batches_its_analyst_turn_and_comes_out_the_same(
    tmp_path: Path,
) -> None:
    gateway = _replay(tmp_path, BEFORE)
    with rs.review_world(gateway, tmp_path / "world", rs.CASES["fired"]) as (_, room):
        room.run_id = "batch"
        run = review_run(room, batch=ReplayBatchTransport(recordings_dir(rs.SUITE)))
        calls = _calls(room)
    [rec] = run.debates
    assert rec.status is DebateStatus.AWAITING_DECISION  # as in the live replay
    assert [x.turn.agent for x in rec.turns] == [AgentRole.ANALYST, AgentRole.RISK, AgentRole.PM]
    assert all(x.turn.grounded for x in rec.turns)
    [note] = [n for n in run.notes if n.startswith("batch ")]
    assert "1 of 1 analyst turns answered at the batch price" in note
    batched = [c for c in calls if c[1] is not None]
    [(purpose, batch_id, cost, attempts)] = batched  # only the analyst's review turn batched
    assert purpose == REVIEW_PURPOSE and (batch_id or "").startswith("msgbatch_replay_")
    assert cost > 0 and attempts == 1
    assert {c[0] for c in calls if c[1] is None} >= {"agent_risk", "agent_pm"}  # the room: live


def test_past_the_deadline_the_reviews_run_live(tmp_path: Path) -> None:
    gateway = _replay(tmp_path, AFTER)
    with rs.review_world(gateway, tmp_path / "world", rs.CASES["quiet"]) as (_, room):
        room.run_id = "batch"
        run = review_run(room, batch=ReplayBatchTransport(recordings_dir(rs.SUITE)))
        calls = _calls(room)
    [rec] = run.debates
    assert rec.status is DebateStatus.NO_ACTION
    assert any("past today's batch deadline (08:30 New York)" in n for n in run.notes)
    assert calls and all(c[1] is None for c in calls)


def test_the_recorded_batch_replays_with_no_network(tmp_path: Path) -> None:
    """`glint llm record glint.agents.review_suite:run_batch`: a real Message Batch, replayed.
    Its folder holds only the batched answer, so a live call here would fail (no recording)."""
    folder = recordings_dir(rs.BATCH_SUITE)
    gateway = Gateway(
        _replay(tmp_path, BEFORE).cfg, ReplayTransport(folder),
        UserDatabase(tmp_path / "real.sqlite"), clock=lambda: BEFORE,
    )  # fmt: skip
    with rs.review_world(gateway, tmp_path / "world", rs.CASES["quiet"]) as (_, room):
        room.run_id = "batch"
        run = review_run(room, batch=ReplayBatchTransport(folder))
        calls = _calls(room)
    [rec] = run.debates
    assert rec.status is DebateStatus.NO_ACTION and rec.turns[0].turn.grounded
    [(purpose, batch_id, cost, attempts)] = calls
    assert purpose == REVIEW_PURPOSE and batch_id is not None and attempts == 1 and cost > 0
    [path] = list(folder.glob("*.json"))
    assert "recorded live in batch msgbatch_" in path.read_text()
