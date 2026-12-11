"""Review fixes: spend in flight is reserved, so concurrent calls can't pass the cap together;
every exit after a send leaves exactly one row; unpriced cache tokens are refused before sending;
non-JSON inputs hash; job bookkeeping failures are recorded."""

import json
import threading
from contextlib import closing
from dataclasses import replace
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from glint.contracts.config import load_llm
from glint.contracts.enums import JobStatus, LlmSurface, ModelRole
from glint.contracts.user import LlmCallRow
from glint.jobs import runner as runner_mod
from glint.jobs.runner import JobRunner
from glint.llm.budget import estimate_cost, month_to_date
from glint.llm.client import Completion, Gateway, PlainReason, build_request
from glint.llm.config import GatewayConfig
from glint.llm.metering import read_calls
from glint.llm.transport import RawResponse, ReplayTransport, Request
from glint.user.db import UserDatabase
from tests.llm.conftest import NOW, PROMPT, PURPOSE, Note, Planter
from tests.llm.test_budget import spend

INPUTS: dict[str, object] = {"company": "Example Corp", "revenue": "$1.24B"}
GOOD = json.dumps({"note": "Revenue was $1.24B.", "conviction": 0.5})
SONNET = load_llm().prices["claude-sonnet-5-5"]


def ask(gateway: Gateway, inputs: dict[str, object] = INPUTS) -> Completion[Note]:
    return gateway.complete(
        purpose=PURPOSE,
        prompt=PROMPT,
        inputs=inputs,
        schema=Note,
        model_role=ModelRole.REASONING,
        surface=LlmSurface.FUND,
    )


def first_estimate(cfg: GatewayConfig) -> float:
    request = build_request(
        model=cfg.model_for(ModelRole.REASONING),
        prompt=PROMPT,
        inputs=INPUTS,
        context=None,
        schema=Note,
        max_tokens=cfg.max_tokens[PURPOSE],
    )
    est = estimate_cost(SONNET, request)
    assert est is not None
    return est


def rows(db: UserDatabase) -> list[LlmCallRow]:
    with closing(db.connect()) as con:
        return list(read_calls(con, db.ensure().id))


class Gate:
    """A transport whose first request waits until the test lets it go."""

    def __init__(self, inner: ReplayTransport) -> None:
        self.inner = inner
        self.entered = threading.Event()
        self.release = threading.Event()
        self.sent = 0

    def send(self, request: Request) -> RawResponse:
        self.sent += 1
        self.entered.set()
        assert self.release.wait(5)
        return self.inner.send(request)


def test_a_second_call_sees_the_first_ones_reservation(
    cfg: GatewayConfig, recordings: Path, user_db: UserDatabase, plant: Planter
) -> None:
    """$100 minus 1.5 estimates spent: two concurrent calls can't both fit, and don't."""
    plant(GOOD, inputs=INPUTS)
    est = first_estimate(cfg)
    spend(user_db, 100.0 - 1.5 * est)
    gate = Gate(ReplayTransport(recordings))
    gateway = Gateway(cfg, gate, user_db, clock=lambda: NOW)

    results: list[Completion[Note]] = []
    first = threading.Thread(target=lambda: results.append(ask(gateway)))
    first.start()
    assert gate.entered.wait(5)  # the first call is in flight, its estimate reserved
    with closing(user_db.connect()) as con:
        in_flight = month_to_date(con, user_db.ensure().id, NOW)
    assert in_flight == pytest.approx(100.0 - 0.5 * est)

    second = ask(gateway)  # same thread as the test: runs while the first is still waiting
    assert second.plain_reason is PlainReason.MONTHLY_BUDGET
    gate.release.set()
    first.join(5)

    assert results[0].ok and gate.sent == 1
    with closing(user_db.connect()) as con:
        settled = month_to_date(con, user_db.ensure().id, NOW)
    # The reservation settled to the actual cost (1,000 in + 100 out at Sonnet prices).
    assert settled == pytest.approx(100.0 - 1.5 * est + 0.003)


def test_an_unexpected_error_after_sending_keeps_one_row_at_the_estimate(
    cfg: GatewayConfig, user_db: UserDatabase
) -> None:
    class Broken:
        def send(self, request: Request) -> RawResponse:
            raise RuntimeError("response could not be read")

    with pytest.raises(RuntimeError):
        ask(Gateway(cfg, Broken(), user_db, clock=lambda: NOW))
    [row] = rows(user_db)
    assert row.attempts == 1 and row.grounded is None
    assert row.cost_usd == pytest.approx(first_estimate(cfg))


def test_a_missing_recording_still_leaves_one_row(
    cfg: GatewayConfig, recordings: Path, user_db: UserDatabase
) -> None:
    with pytest.raises(Exception, match="no recording"):
        ask(Gateway(cfg, ReplayTransport(recordings), user_db, clock=lambda: NOW))
    assert len(rows(user_db)) == 1


def test_unset_cache_prices_are_refused_before_sending(
    cfg: GatewayConfig, recordings: Path, user_db: UserDatabase
) -> None:
    model = cfg.model_for(ModelRole.REASONING)
    no_cache = cfg.prices[model].model_copy(update={"cache_read_per_mtok": None})
    unpriced = replace(cfg, prices={**cfg.prices, model: no_cache})

    class Never:
        def send(self, request: Request) -> RawResponse:
            raise AssertionError("must not be sent")

    result = ask(Gateway(unpriced, Never(), user_db, clock=lambda: NOW))
    assert result.plain_reason is PlainReason.UNPRICED and rows(user_db) == []


def test_dates_and_decimals_in_inputs_are_fine(gateway: Gateway, plant: Planter) -> None:
    inputs: dict[str, object] = {"as_of": date(2026, 11, 24), "revenue": Decimal("1.24")}
    plant(json.dumps({"note": "As of 2026-11-24.", "conviction": 0.5}), inputs=inputs)
    assert ask(gateway, inputs).ok


def test_job_bookkeeping_failure_is_recorded(
    user_db: UserDatabase, monkeypatch: pytest.MonkeyPatch
) -> None:
    def busy(*_args: object, **_kwargs: object) -> None:
        raise RuntimeError("database is locked")

    monkeypatch.setattr(runner_mod, "mark_done", busy)
    runner = JobRunner(user_db, clock=lambda: NOW)
    try:
        job = runner.submit("k", lambda: None)
        row = runner.wait(job.id, timeout=5)
    finally:
        runner.shutdown()
    assert row.status is JobStatus.FAILED
    assert row.error is not None and "bookkeeping failed" in row.error
