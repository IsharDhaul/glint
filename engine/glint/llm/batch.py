"""The batch path (WT-68 step 3, NEBULA.md N7): scheduled, independent calls at half price.

Two ways to fill a batch, one way to use it:

    run = BatchRun(gateway, batch_transport, run_id=run_id)
    run.add(purpose=..., prompt=..., inputs=..., schema=..., model_role=..., surface=...,
            work=Work.SCHEDULED)                  # a call built by hand, as `complete` takes it
    with run.collecting():                        # or: run the caller once; each batchable
        try: caller()                             # `complete` it reaches is queued, and the
        except BatchCollected: pass               # caller is stopped there (nothing written)
    run.submit()                                  # after the refresh
    run.wait()                                    # poll; at the deadline, give up and cancel
    caller()                                      # the real run: answers are prefetched
    run.close()                                   # settle any answer nobody asked for

The answers are prefetched, never returned: a call later made with the same request through
`Gateway.complete` takes the batch's answer as its first attempt. It then goes through grounding
exactly as a live answer does, and a retry after a failed check is one live call (the gateway's
second attempt). A call whose result isn't back by `batch.deadline` (New York time, config), or
came back errored, is simply asked live. Grounding is untouched.

What may batch: purposes in `batch.purposes`, never work a person started (the room you watch
never batches: `Work.REQUESTED` is refused). A call the answer cache already answers, or that the
spend ladder would hold back, isn't submitted.

Money: before submitting, each call is checked against the caps and reserved at the batch price
(the estimate × `batch.price_fraction`) as its `llm_calls` row, carrying the batch id: the same
reservation a live call writes. The row is settled when the answer is used. An answer that came
back but was never asked for is settled to its cost (it was billed); a result that never came
back keeps the estimate (what was billed is unknown: erring high, WT-21's rule); an errored
result is settled to $0 (errored requests aren't billed). Batch cache hits are best effort, so
estimates never count on one.
"""

import time
from collections.abc import Callable, Generator, Mapping
from contextlib import contextmanager, suppress
from dataclasses import dataclass, field
from datetime import datetime
from datetime import time as clock_time
from typing import TYPE_CHECKING, Any
from zoneinfo import ZoneInfo

from pydantic import BaseModel

from glint.contracts.enums import LlmSurface, ModelRole
from glint.core.log import get_logger, log_event
from glint.llm.ladder import Work
from glint.llm.prompts import Prompt
from glint.llm.transport import (
    BatchResult,
    BatchStatus,
    BatchSubmitUncertainError,
    BatchTransport,
    ModelCallError,
    RawResponse,
    Request,
    request_key,
)

__all__ = ["BatchCollected", "BatchResult", "BatchRun", "BatchStatus", "BatchTransport"]

if TYPE_CHECKING:
    from glint.llm.client import Gateway, PreparedCall

log = get_logger("glint.llm.batch")

NEW_YORK = ZoneInfo("America/New_York")


class BatchCollected(BaseException):
    """Raised by `Gateway.complete` while collecting: the call is queued, the caller stops.

    A BaseException, so a caller's `except Exception` (a debate's room_error row) lets it pass
    and nothing is written for a call that hasn't been asked yet."""


def deadline_at(now: datetime, at: clock_time) -> datetime:
    """Today's `at` in New York, as an aware datetime (the date is New York's, not UTC's)."""
    local = now.astimezone(NEW_YORK)
    return local.replace(hour=at.hour, minute=at.minute, second=at.second, microsecond=0)


@dataclass
class Prefetch:
    """A submitted call: its reservation row, and its answer once the batch ends."""

    custom_id: str
    row_id: str
    created_at: datetime
    estimate_usd: float
    price_fraction: float
    model: str
    batch_id: str | None = None
    response: RawResponse | None = None
    error: str | None = None
    returned: bool = False  # a result (answer or error) came back


@dataclass(frozen=True)
class BatchOutcome:
    batch_id: str | None
    submitted: int
    answered: int
    errored: int
    late: int  # not back by the deadline: asked live instead
    deadline: datetime


@dataclass
class _Queued:
    key: str
    request: Request
    call: "PreparedCall"


@dataclass
class BatchRun:
    """One batch: calls queued, submitted once, waited for once, closed once."""

    gateway: "Gateway"
    transport: BatchTransport
    run_id: str | None = None
    sleep: Callable[[float], None] = time.sleep
    batch_id: str | None = None
    _queued: list[_Queued] = field(default_factory=list["_Queued"])
    _prefetched: dict[str, Prefetch] = field(default_factory=dict[str, Prefetch])

    def batchable(self, purpose: str, work: Work) -> bool:
        return work is not Work.REQUESTED and purpose in self.gateway.cfg.batch_purposes

    def add(
        self,
        *,
        purpose: str,
        prompt: Prompt,
        inputs: Mapping[str, Any],
        schema: type[BaseModel],
        model_role: ModelRole,
        surface: LlmSurface,
        work: Work,
        context: Mapping[str, Any] | None = None,
        ref_kind: str | None = None,
        ref_id: str | None = None,
    ) -> bool:
        """Queue one call built by hand. False: it won't batch (answer cache, ladder)."""
        if work is Work.REQUESTED:
            raise ValueError("work a person started never batches (NEBULA.md N7)")
        if purpose not in self.gateway.cfg.batch_purposes:
            raise ValueError(f"{purpose!r} isn't in batch.purposes in config/llm.yaml")
        call = self.gateway.prepare(
            purpose=purpose,
            prompt=prompt,
            inputs=inputs,
            schema=schema,
            model_role=model_role,
            surface=surface,
            context=context,
            run_id=self.run_id,
            ref_kind=ref_kind,
            ref_id=ref_id,
        )
        return self.queue(call, work)

    def queue(self, call: "PreparedCall", work: Work) -> bool:
        """Queue a prepared call (`collecting` does this from `complete`)."""
        if self.batch_id is not None:
            raise ValueError("this batch was already submitted")
        if self.gateway.cached(call) or self.gateway.would_hold(work):
            return False
        request = call.request()
        key = request_key(request)
        if all(q.key != key for q in self._queued):  # the same question twice is asked once
            self._queued.append(_Queued(key, request, call))
        return True

    @property
    def queued(self) -> int:
        return len(self._queued)

    @contextmanager
    def collecting(self) -> Generator["BatchRun"]:
        """While open, `Gateway.complete` queues batchable calls and raises `BatchCollected`."""
        if self.gateway.collector is not None:
            raise ValueError("the gateway is already collecting for another batch")
        self.gateway.collector = self
        try:
            yield self
        finally:
            self.gateway.collector = None

    def submit(self) -> str | None:
        """Reserve and submit everything queued: the batch id, or None if nothing fit."""
        if self.batch_id is not None:
            raise ValueError("this batch was already submitted")
        fraction = self.gateway.cfg.batch_price_fraction
        if fraction is None:
            raise ValueError("batch.price_fraction isn't set in config/llm.yaml (principle 8)")
        items: list[tuple[str, Request]] = []
        for n, q in enumerate(self._queued):
            reserved = self.gateway.reserve_batched(q.call, q.request, fraction)
            if reserved is None:  # over a cap or unpriced: the call is refused live, as usual
                continue
            row_id, created_at, estimate = reserved
            custom_id = f"c{n:05d}"
            self._prefetched[q.key] = Prefetch(
                custom_id, row_id, created_at, estimate, fraction, q.call.model
            )
            items.append((custom_id, q.request))
        if not items:
            return None
        try:
            batch_id = self.transport.submit(items)
        except (
            BatchSubmitUncertainError
        ):  # it may have been accepted and billed: keep the estimates
            self._prefetched.clear()
            raise
        except BaseException:  # refused, or never sent: nothing was billed
            self.gateway.release([f.row_id for f in self._prefetched.values()])
            self._prefetched.clear()
            raise
        self.batch_id = batch_id
        for f in self._prefetched.values():
            f.batch_id = batch_id
        self.gateway.mark_batched([f.row_id for f in self._prefetched.values()], batch_id)
        log_event(log, "llm_batch_submitted", batch_id=batch_id, requests=len(items))
        return batch_id

    def wait(self) -> BatchOutcome:
        """Poll until the batch ends or the deadline passes, then hand the answers over."""
        cfg = self.gateway.cfg
        if cfg.batch_deadline is None or cfg.batch_poll_seconds is None:
            raise ValueError("batch.deadline and batch.poll_seconds must be set in config/llm.yaml")
        deadline = deadline_at(self.gateway.clock(), cfg.batch_deadline)
        if self.batch_id is None:
            return BatchOutcome(None, 0, 0, 0, 0, deadline)
        try:
            self._poll(deadline, cfg.batch_poll_seconds)
        except ModelCallError as exc:  # the API failed mid-wait: whatever isn't back is late
            log_event(log, "llm_batch_failed", batch_id=self.batch_id, error=str(exc))
            with suppress(ModelCallError):
                self.transport.cancel(self.batch_id)
        self.gateway.prefetch(self._prefetched)
        fs = list(self._prefetched.values())
        answered = sum(1 for f in fs if f.response is not None)
        errored = sum(1 for f in fs if f.returned and f.response is None)
        late = sum(1 for f in fs if not f.returned)
        log_event(log, "llm_batch_done", batch_id=self.batch_id, answered=answered, late=late)
        return BatchOutcome(self.batch_id, len(fs), answered, errored, late, deadline)

    def _poll(self, deadline: datetime, poll_seconds: int) -> None:
        assert self.batch_id is not None
        while self.transport.status(self.batch_id) is not BatchStatus.ENDED:
            if self.gateway.clock() >= deadline:
                self.transport.cancel(self.batch_id)
                log_event(log, "llm_batch_late", batch_id=self.batch_id)
                return
            self.sleep(poll_seconds)
        by_id = {f.custom_id: f for f in self._prefetched.values()}
        for r in self.transport.results(self.batch_id):
            f = by_id.get(r.custom_id)
            if f is not None:
                f.response, f.error, f.returned = r.response, r.error, True

    def close(self) -> None:
        """Settle every answer the real run didn't ask for (see the module's note on money)."""
        self.gateway.settle_unused(list(self._prefetched.values()))
