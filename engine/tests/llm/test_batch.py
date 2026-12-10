"""The batch path (WT-68 step 3): submit, poll and replay with no network; a batched answer is
grounded like a live one and a failed check retries live once; the deadline falls back to live;
money is reserved at the batch price and settled from what came back."""

from collections.abc import Sequence
from contextlib import closing
from dataclasses import replace
from datetime import datetime, time, timedelta
from pathlib import Path
from typing import Any

import pytest

from glint.contracts.enums import LlmSurface, ModelRole
from glint.llm.batch import BatchCollected, BatchRun, deadline_at
from glint.llm.budget import actual_cost, estimate_cost
from glint.llm.client import Gateway, build_request, source_text
from glint.llm.config import GatewayConfig
from glint.llm.grounding import GroundingRules, check
from glint.llm.ladder import Work
from glint.llm.transport import (
    BatchResult,
    BatchStatus,
    RawResponse,
    ReplayBatchTransport,
    ReplayTransport,
    Request,
    Usage,
)
from glint.user.db import UserDatabase
from tests.llm.conftest import NOW, PROMPT, PURPOSE, Note, Planter

GOOD = '{"note": "Revenue was 120 in the year.", "conviction": 0.6}'
INVENTED = '{"note": "Revenue was 999 in the year.", "conviction": 0.6}'
INPUTS = {"revenue": 120}


@pytest.fixture
def bcfg(cfg: GatewayConfig) -> GatewayConfig:
    return replace(
        cfg,
        batch_purposes=(PURPOSE,),
        batch_price_fraction=0.5,
        batch_deadline=time(8, 30),
        batch_poll_seconds=60,
    )


class Clock:
    def __init__(self, now: datetime) -> None:
        self.now = now

    def __call__(self) -> datetime:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += timedelta(seconds=seconds)


class Refuses:
    """A live transport that must not be used."""

    def send(self, request: Request) -> RawResponse:
        raise AssertionError("a batched answer was asked live")


class Counting(ReplayTransport):
    sent = 0

    def send(self, request: Request) -> RawResponse:
        self.sent += 1
        return super().send(request)


class Stuck:
    """A batch that never ends, or ends with every request errored."""

    def __init__(self, *, errored: bool = False) -> None:
        self.errored = errored
        self.items: list[tuple[str, Request]] = []
        self.canceled = False

    def submit(self, items: Sequence[tuple[str, Request]]) -> str:
        self.items = list(items)
        return "msgbatch_stuck"

    def status(self, batch_id: str) -> BatchStatus:
        return BatchStatus.ENDED if self.errored else BatchStatus.IN_PROGRESS

    def results(self, batch_id: str) -> list[BatchResult]:
        return [BatchResult(cid, None, "overloaded_error") for cid, _ in self.items]

    def cancel(self, batch_id: str) -> None:
        self.canceled = True


def _gateway(bcfg: GatewayConfig, transport: Any, user_db: UserDatabase, clock: Clock) -> Gateway:
    return Gateway(bcfg, transport, user_db, clock=clock)


def _add(run: BatchRun, work: Work = Work.SCHEDULED) -> bool:
    return run.add(
        purpose=PURPOSE, prompt=PROMPT, inputs=INPUTS, schema=Note,
        model_role=ModelRole.REASONING, surface=LlmSurface.RESEARCH, work=work,
    )  # fmt: skip


def _ask(gateway: Gateway, work: Work = Work.SCHEDULED) -> Any:
    return gateway.complete(
        purpose=PURPOSE, prompt=PROMPT, inputs=INPUTS, schema=Note,
        model_role=ModelRole.REASONING, surface=LlmSurface.RESEARCH, work=work, run_id="r1",
    )  # fmt: skip


def _rows(user_db: UserDatabase) -> list[tuple[Any, ...]]:
    with closing(user_db.connect()) as con:
        return con.execute(
            "SELECT cost_usd, attempts, batch_id, grounded FROM llm_calls ORDER BY created_at"
        ).fetchall()


def _request(bcfg: GatewayConfig, retry_of: tuple[str, str] | None = None) -> Request:
    return build_request(
        model=bcfg.model_for(ModelRole.REASONING, PURPOSE), prompt=PROMPT, inputs=INPUTS,
        context=None, schema=Note, max_tokens=bcfg.max_tokens[PURPOSE], retry_feedback=retry_of,
    )  # fmt: skip


def test_a_batched_answer_is_used_at_half_price_with_no_live_call(
    bcfg: GatewayConfig, user_db: UserDatabase, recordings: Path, plant: Planter
) -> None:
    plant(GOOD, inputs=INPUTS)
    clock = Clock(NOW)  # 07:00 in New York: before the 08:30 deadline
    gateway = _gateway(bcfg, Refuses(), user_db, clock)
    run = BatchRun(gateway, ReplayBatchTransport(recordings), run_id="r1", sleep=clock.sleep)
    assert _add(run) and run.queued == 1
    batch_id = run.submit()
    assert batch_id is not None and batch_id.startswith("msgbatch_replay_")
    [(reserved, attempts, row_batch, _)] = _rows(user_db)  # reserved at the batch price
    price = bcfg.prices[bcfg.model_for(ModelRole.REASONING, PURPOSE)]
    est = estimate_cost(price, _request(bcfg))
    assert est is not None
    assert reserved == pytest.approx(est * 0.5) and attempts == 0 and row_batch == batch_id
    outcome = run.wait()
    assert (outcome.submitted, outcome.answered, outcome.late, outcome.errored) == (1, 1, 0, 0)
    done = _ask(gateway)
    run.close()
    assert done.answer is not None and done.grounding.passed
    paid = actual_cost(price, Usage(1_000, 100)) * 0.5
    assert done.cost_usd == pytest.approx(paid)
    [(cost, attempts, row_batch, grounded)] = _rows(user_db)  # one row, settled in place
    assert cost == pytest.approx(paid) and attempts == 1 and row_batch == batch_id and grounded


def test_a_batched_answer_that_fails_grounding_retries_live_once(
    bcfg: GatewayConfig, user_db: UserDatabase, recordings: Path, plant: Planter
) -> None:
    plant(INVENTED, inputs=INPUTS)  # the batch's answer invents a number
    rules = GroundingRules(LlmSurface.RESEARCH, bcfg.verdict_phrases, None)
    first = check(Note.model_validate_json(INVENTED), source_text(INPUTS, None), rules)
    assert first  # it fails the check
    plant(GOOD, inputs=INPUTS, retry_of=(INVENTED, "\n".join(f"- {r}" for r in first)))
    clock = Clock(NOW)
    live = Counting(recordings)
    gateway = _gateway(bcfg, live, user_db, clock)
    run = BatchRun(gateway, ReplayBatchTransport(recordings), run_id="r1", sleep=clock.sleep)
    _add(run)
    batch_id = run.submit()
    run.wait()
    done = _ask(gateway)
    run.close()
    # grounding is untouched: the batched answer was checked, failed, and the one retry was live
    assert done.answer is not None and live.sent == 1
    assert done.grounding is not None and done.grounding.attempts == 2 and done.grounding.passed
    price = bcfg.prices[bcfg.model_for(ModelRole.REASONING, PURPOSE)]
    one = actual_cost(price, Usage(1_000, 100))
    [(cost, attempts, row_batch, grounded)] = _rows(user_db)
    assert cost == pytest.approx(one * 0.5 + one)  # half price for the batch, full for the retry
    assert attempts == 2 and row_batch == batch_id and grounded


def test_the_deadline_cancels_and_asks_live(
    bcfg: GatewayConfig, user_db: UserDatabase, recordings: Path, plant: Planter
) -> None:
    plant(GOOD, inputs=INPUTS)
    clock = Clock(NOW)
    live = Counting(recordings)
    gateway = _gateway(bcfg, live, user_db, clock)
    stuck = Stuck()
    run = BatchRun(gateway, stuck, run_id="r1", sleep=clock.sleep)
    _add(run)
    run.submit()
    outcome = run.wait()
    assert stuck.canceled and outcome.late == 1 and outcome.answered == 0
    assert clock.now >= deadline_at(NOW, time(8, 30))  # it polled on the replay clock until then
    done = _ask(gateway)
    run.close()
    assert done.answer is not None and live.sent == 1
    price = bcfg.prices[bcfg.model_for(ModelRole.REASONING, PURPOSE)]
    est = estimate_cost(price, _request(bcfg))
    assert est is not None
    # what the batch billed is unknown, so its estimate stays; the live answer is added
    [(cost, attempts, row_batch, _)] = _rows(user_db)
    assert cost == pytest.approx(est * 0.5 + actual_cost(price, Usage(1_000, 100)))
    assert attempts == 1 and row_batch == "msgbatch_stuck"


def test_an_errored_result_costs_nothing_and_is_asked_live(
    bcfg: GatewayConfig, user_db: UserDatabase, recordings: Path, plant: Planter
) -> None:
    plant(GOOD, inputs=INPUTS)
    clock = Clock(NOW)
    live = Counting(recordings)
    gateway = _gateway(bcfg, live, user_db, clock)
    run = BatchRun(gateway, Stuck(errored=True), run_id="r1", sleep=clock.sleep)
    _add(run)
    run.submit()
    assert run.wait().errored == 1
    done = _ask(gateway)
    price = bcfg.prices[bcfg.model_for(ModelRole.REASONING, PURPOSE)]
    assert done.answer is not None and live.sent == 1
    [(cost, _, _, _)] = _rows(user_db)
    assert cost == pytest.approx(actual_cost(price, Usage(1_000, 100)))


def test_an_answer_nobody_asked_for_is_settled_to_what_it_cost(
    bcfg: GatewayConfig, user_db: UserDatabase, recordings: Path, plant: Planter
) -> None:
    plant(GOOD, inputs=INPUTS)
    clock = Clock(NOW)
    gateway = _gateway(bcfg, Refuses(), user_db, clock)
    run = BatchRun(gateway, ReplayBatchTransport(recordings), run_id="r1", sleep=clock.sleep)
    _add(run)
    run.submit()
    run.wait()
    run.close()
    price = bcfg.prices[bcfg.model_for(ModelRole.REASONING, PURPOSE)]
    [(cost, attempts, _, grounded)] = _rows(user_db)
    assert cost == pytest.approx(actual_cost(price, Usage(1_000, 100)) * 0.5)
    assert attempts == 1 and grounded is None  # billed, never read


def test_work_a_person_started_never_batches(
    bcfg: GatewayConfig, user_db: UserDatabase, recordings: Path
) -> None:
    gateway = _gateway(bcfg, Refuses(), user_db, Clock(NOW))
    run = BatchRun(gateway, ReplayBatchTransport(recordings))
    with pytest.raises(ValueError, match="never batches"):
        _add(run, Work.REQUESTED)
    # a requested call made while collecting just runs (here: the refusing transport)
    with run.collecting(), pytest.raises(AssertionError, match="asked live"):
        _ask(gateway, Work.REQUESTED)
    assert run.queued == 0


def test_collecting_queues_a_scheduled_call_and_stops_its_caller(
    bcfg: GatewayConfig, user_db: UserDatabase, recordings: Path
) -> None:
    gateway = _gateway(bcfg, Refuses(), user_db, Clock(NOW))
    run = BatchRun(gateway, ReplayBatchTransport(recordings))
    with run.collecting(), pytest.raises(BatchCollected):
        _ask(gateway)
    assert run.queued == 1 and gateway.collector is None
    assert _rows(user_db) == []  # nothing is written until it is submitted


def test_a_purpose_not_in_config_never_batches(
    cfg: GatewayConfig, user_db: UserDatabase, recordings: Path
) -> None:
    gateway = _gateway(replace(cfg, batch_purposes=()), Refuses(), user_db, Clock(NOW))
    with pytest.raises(ValueError, match=r"batch\.purposes"):
        _add(BatchRun(gateway, ReplayBatchTransport(recordings)))


def test_the_deadline_is_new_york_time() -> None:
    at = deadline_at(NOW, time(8, 30))
    assert at.hour == 8 and at.minute == 30 and str(at.tzinfo) == "America/New_York"
    assert at > NOW  # NOW is 07:00 in New York
