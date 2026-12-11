"""`Gateway.complete`: the way Glint code asks a model for one answer (PLAN.md §4.5).
`Gateway.converse`, at the end, asks one round of a conversation with tools (`glint.llm.chat`).

    result = gateway.complete(
        purpose="research_narrative", prompt=prompt, inputs={...}, schema=Narrative,
        model_role=ModelRole.REASONING, surface=LlmSurface.RESEARCH,
    )
    if result.answer is None:      # the plain view, and result.plain_reason says why
        ...

The request (docs/decisions/WT-21.md has the dated reasoning):

- **Structured output.** The answer's pydantic model becomes `output_config.format` (a JSON
  schema), and the text is validated against the model. Refusals and `max_tokens` cut-offs can
  still break the schema, so validation is part of grounding, never assumed.
- **Prompt caching.** The system prompt, then `context` (the stable part every turn re-reads, such
  as a digest), carry one explicit 5-minute breakpoint at the end of the stable prefix; `inputs`
  (what varies per call) come after it. Inputs are rendered as sorted-key JSON so the same inputs
  always give the same bytes.
- **No server-side fallback model, no sampling parameters, no prefill.** A refusal is the plain
  view; a different model would be billed at a different rate than the one estimated.
"""

import json
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from contextlib import closing
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Literal, Protocol

from pydantic import BaseModel, ValidationError

from glint.contracts.config import ModelPrice
from glint.contracts.enums import ChatEffort, LlmMode, LlmSurface, ModelRole
from glint.contracts.llm import GroundingResult
from glint.contracts.user import LlmCallRow, LlmLadderEventRow
from glint.core.log import get_logger, log_event
from glint.llm import ladder
from glint.llm.batch import BatchCollected, BatchRun, Prefetch
from glint.llm.budget import (
    BudgetCheck,
    Verdict,
    actual_cost,
    check_budget,
    month_start,
    month_to_date,
    run_spent,
)
from glint.llm.cache import AnswerCache, cache_key
from glint.llm.chat import (
    CHAT_PURPOSE,
    ChatRequestError,
    Round,
    ToolSpec,
    build_chat_request,
    stop_outcome,
)
from glint.llm.config import GatewayConfig
from glint.llm.grounding import GroundingRules, TickerResolver, check, numeric_inputs
from glint.llm.ladder import Hold, Work
from glint.llm.metering import record_call, update_call
from glint.llm.prompts import Prompt
from glint.llm.reasons import PlainReason  # callers import it from here, as before
from glint.llm.transport import (
    ZERO_USAGE,
    BlockResponse,
    ChatTransport,
    LlmError,
    ModelCallError,
    ModelCallUncertainError,
    RawResponse,
    Request,
    Transport,
    Usage,
    output_schema,
    request_key,
)
from glint.user.db import UserDatabase, new_id

log = get_logger("glint.llm")

CacheTtl = Literal["5m", "1h"]


@dataclass(frozen=True)
class Completion[T: BaseModel]:
    """A grounded answer, or `answer=None` with the reason the plain view is shown instead."""

    answer: T | None
    plain_reason: PlainReason | None
    grounding: GroundingResult | None  # None: nothing reached the model (key, budget, price)
    model: str
    prompt_name: str
    prompt_version: str
    usage: Usage
    cost_usd: float
    cache_hit: bool
    call_id: str | None  # the llm_calls row; None when nothing was sent
    budget_warning: bool = False
    messages: list[str] = field(default_factory=list[str])

    @property
    def ok(self) -> bool:
        return self.answer is not None


def render_inputs(tag: str, values: Mapping[str, Any]) -> str:
    """Inputs as the model reads them: one tagged block of sorted-key, indented JSON."""
    body = json.dumps(values, sort_keys=True, indent=2, ensure_ascii=False, default=str)
    return f"<{tag}>\n{body}\n</{tag}>"


def source_text(inputs: Mapping[str, Any], context: Mapping[str, Any] | None) -> str:
    """Everything the model was given to quote from, exactly as rendered into the prompt."""
    parts = [render_inputs("context", context)] if context else []
    return "\n".join([*parts, render_inputs("inputs", inputs)])


def build_request(
    *,
    model: str,
    prompt: Prompt,
    inputs: Mapping[str, Any],
    context: Mapping[str, Any] | None,
    schema: type[BaseModel],
    max_tokens: int,
    retry_feedback: tuple[str, str] | None = None,
    ttl: CacheTtl = "5m",
) -> Request:
    """The exact body sent to `messages.create`. Pure: the same arguments give the same bytes.

    `ttl` is the breakpoint's lifetime. "5m" is the API's default and is sent as a bare
    `{"type": "ephemeral"}`, so every request (and recording) from before WT-68 is unchanged.
    """
    breakpoint_: dict[str, Any] = {"type": "ephemeral"}
    if ttl == "1h":
        breakpoint_["ttl"] = "1h"
    content: list[dict[str, Any]] = []
    system: list[dict[str, Any]] = [{"type": "text", "text": prompt.system}]
    if context:
        content.append(
            {
                "type": "text",
                "text": render_inputs("context", context),
                "cache_control": breakpoint_,
            }
        )
    else:
        system[-1]["cache_control"] = breakpoint_
    content.append({"type": "text", "text": render_inputs("inputs", inputs)})
    messages: list[dict[str, Any]] = [{"role": "user", "content": content}]
    if retry_feedback is not None:
        previous, reasons = retry_feedback
        messages.append({"role": "assistant", "content": [{"type": "text", "text": previous}]})
        messages.append(
            {
                "role": "user",
                "content": [
                    {
                        "type": "text",
                        "text": "Your answer was rejected by Glint's grounding check:\n"
                        f"{reasons}\n"
                        "Answer again in the same format. Use only figures and tickers that "
                        "appear in the inputs.",
                    }
                ],
            }
        )
    return {
        "model": model,
        "max_tokens": max_tokens,
        "system": system,
        "messages": messages,
        "output_config": {"format": {"type": "json_schema", "schema": output_schema(schema)}},
    }


def parse_answer[T: BaseModel](raw: RawResponse, schema: type[T]) -> tuple[T | None, str | None]:
    """The answer as `schema`, or why it isn't one."""
    if raw.stop_reason == "max_tokens":
        return None, "the answer was cut off at max_tokens"
    try:
        return schema.model_validate_json(raw.text), None
    except ValidationError as exc:
        first = exc.errors()[0]
        where = ".".join(str(p) for p in first["loc"]) or "(root)"
        return None, f"the answer doesn't match the schema at {where}: {first['msg']}"


@dataclass(frozen=True)
class PreparedCall:
    """Everything one `complete` was asked, resolved (model, max_tokens, owner)."""

    purpose: str
    prompt: Prompt
    inputs: Mapping[str, Any]
    context: Mapping[str, Any] | None
    schema: type[BaseModel]
    model_role: ModelRole
    surface: LlmSurface
    model: str
    max_tokens: int
    owner_id: str
    run_id: str | None
    ref_kind: str | None
    ref_id: str | None
    cache_key: str
    ttl: CacheTtl = "5m"

    def request(self, feedback: tuple[str, str] | None = None) -> Request:
        return build_request(
            model=self.model,
            prompt=self.prompt,
            inputs=self.inputs,
            context=self.context,
            schema=self.schema,
            max_tokens=self.max_tokens,
            retry_feedback=feedback,
            ttl=self.ttl,
        )


class _Metered(Protocol):
    """What a call's `llm_calls` row and its reservation need to know about it: an answer
    (`PreparedCall`) and a chat round (`ChatCall`) are metered by the same code."""

    @property
    def purpose(self) -> str: ...
    @property
    def prompt(self) -> Prompt: ...
    @property
    def surface(self) -> LlmSurface: ...
    @property
    def model_role(self) -> ModelRole: ...
    @property
    def model(self) -> str: ...
    @property
    def owner_id(self) -> str: ...
    @property
    def run_id(self) -> str | None: ...
    @property
    def ref_kind(self) -> str | None: ...
    @property
    def ref_id(self) -> str | None: ...


@dataclass(frozen=True)
class ChatCall:
    """One round of a conversation, resolved (the checked model and effort, max_tokens, owner)."""

    purpose: str
    prompt: Prompt
    surface: LlmSurface
    model_role: ModelRole
    model: str
    effort: ChatEffort
    max_tokens: int
    owner_id: str
    run_id: str | None
    ref_kind: str | None
    ref_id: str | None


@dataclass
class _Tally:
    """What a call has sent and spent so far, across attempts."""

    usage: Usage = ZERO_USAGE
    cost: float = 0.0
    attempts: int = 0
    latency_s: float = 0.0
    warned: bool = False
    cache_hit: bool = False
    reasons: list[str] = field(default_factory=list[str])
    row_id: str | None = None  # the call's llm_calls row, written when the first send is reserved
    created_at: datetime | None = None
    pending: float = 0.0  # the reserved estimate for a request whose actual cost isn't known yet
    batch_id: str | None = None  # the Message Batch the first attempt went through (WT-68)
    price_fraction: float = 1.0  # the share of list price that attempt paid
    fell_back: bool = False  # the batch gave no answer (late or errored): asked live instead


class Gateway:
    """One per process (or per test). Calls are thread-safe: each opens its own SQLite
    connection. The batch path's state is not shared safely: `collector` is set by one command
    for its own calls (`glint fund review --batch`), so a gateway serving other threads (the API)
    must never collect. Prefetched answers are taken under a lock."""

    def __init__(
        self,
        cfg: GatewayConfig,
        transport: Transport | None,
        user_db: UserDatabase,
        *,
        cache: AnswerCache | None = None,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self.cfg = cfg
        self.transport = transport
        self.user_db = user_db
        self.cache = cache
        self.clock = clock
        self.collector: BatchRun | None = None  # set while a batch is collecting (WT-68)
        self._prefetched: dict[str, Prefetch] = {}  # request key → a batch's answer
        self._lock = threading.Lock()  # guards `_prefetched`

    def complete[T: BaseModel](
        self,
        *,
        purpose: str,
        prompt: Prompt,
        inputs: Mapping[str, Any],
        schema: type[T],
        model_role: ModelRole,
        surface: LlmSurface,
        context: Mapping[str, Any] | None = None,
        tickers: TickerResolver | None = None,
        run_id: str | None = None,
        ref_kind: str | None = None,
        ref_id: str | None = None,
        work: Work = Work.REQUESTED,
    ) -> Completion[T]:
        """Ask once, check the answer, retry once with the reasons, else the plain view.

        `tickers` resolves a ticker through the build's search index (grounding rejects any it
        can't resolve). On the tool surface, `inputs` and `context` may hold no raw numbers.
        `run_id` groups calls under one per-run budget; `ref_kind`/`ref_id` say what it was for.
        `work` says what the call is part of: near the cap the spend ladder holds back optional
        work (`glint.llm.ladder`). The default, work a person started, is never held back.
        """
        call = self.prepare(
            purpose=purpose,
            prompt=prompt,
            inputs=inputs,
            schema=schema,
            model_role=model_role,
            surface=surface,
            context=context,
            run_id=run_id,
            ref_kind=ref_kind,
            ref_id=ref_id,
        )
        rules = GroundingRules(surface, self.cfg.verdict_phrases, tickers)
        tally = _Tally()
        collector = self.collector
        if collector is not None:  # collecting: queue what may batch, and stop the caller here
            if collector.batchable(purpose, work):
                collector.queue(call, work)
            raise BatchCollected(purpose)
        hit = self._from_cache(call, schema, rules, tally)
        if hit is not None:
            return hit  # an answer-cache hit costs nothing, so the ladder lets it through
        held = None
        if not self._has_prefetched(call):  # a batch's answer is already paid for: it is used
            held = self.hold(work, purpose=purpose, run_id=run_id, ref_kind=ref_kind, ref_id=ref_id)
        if held is not None:
            return self._finish(call, tally, None, PlainReason.SPEND_LADDER, message=held.message)
        if self.transport is None:
            return self._finish(
                call, tally, None, PlainReason.NO_API_KEY, message="no ANTHROPIC_API_KEY"
            )
        return self._ask(call, schema, rules, tally, self.transport)

    def prepare(
        self,
        *,
        purpose: str,
        prompt: Prompt,
        inputs: Mapping[str, Any],
        schema: type[BaseModel],
        model_role: ModelRole,
        surface: LlmSurface,
        context: Mapping[str, Any] | None = None,
        run_id: str | None = None,
        ref_kind: str | None = None,
        ref_id: str | None = None,
    ) -> PreparedCall:
        """Everything a call will send, resolved (model, max_tokens, TTL, owner); sends nothing."""
        if surface is LlmSurface.TOOL:
            sent = numeric_inputs({"inputs": inputs, "context": context or {}})
            if sent:
                raise ValueError(f"the tool surface sends no company numbers; got {sent}")
        return PreparedCall(
            purpose=purpose,
            prompt=prompt,
            inputs=inputs,
            context=context,
            schema=schema,
            model_role=model_role,
            surface=surface,
            model=self.cfg.model_for(model_role, purpose),
            max_tokens=self._max_tokens(purpose),
            owner_id=self.user_db.ensure().id,
            run_id=run_id,
            ref_kind=ref_kind,
            ref_id=ref_id,
            cache_key=cache_key(
                model=self.cfg.model_for(model_role, purpose),
                prompt=prompt,
                schema=output_schema(schema),
                inputs=inputs,
                context=context,
            ),
            ttl=self.cfg.context_ttl,
        )

    # --- the batch path (WT-68 step 3; glint.llm.batch) ---------------------------------------

    def cached(self, call: PreparedCall) -> bool:
        """The answer cache holds an answer for this call (the gateway would read it)."""
        if self.cache is None or self.cfg.mode is LlmMode.RECORD:
            return False
        return self.cache.get(call.cache_key) is not None

    def would_hold(self, work: Work) -> bool:
        """The spend ladder would hold `work` back now (no event is written)."""
        if work is Work.REQUESTED:
            return False
        with closing(self.user_db.connect()) as con:
            spent = month_to_date(con, self.user_db.ensure().id, self.clock())
        return ladder.check(work, spent, self.cfg.ladder) is not None

    def reserve_batched(
        self, call: PreparedCall, request: Request, price_fraction: float
    ) -> tuple[str, datetime, float] | None:
        """Reserve a batched call at the batch price: (row id, created_at, estimate), or None
        when the caps or the price refuse it (it then runs live, and is refused there). The row
        is a reservation like a live call's: attempts 0 until an answer is used."""
        tally = _Tally()
        price = self.cfg.prices.get(call.model)
        budget = self._reserve(price, request, call, tally, price_fraction)
        if budget.verdict is not Verdict.OK:
            return None
        assert tally.row_id is not None and tally.created_at is not None
        return tally.row_id, tally.created_at, tally.pending

    def release(self, row_ids: list[str]) -> None:
        """Drop reservations for a batch that was never submitted: nothing was sent."""
        with closing(self.user_db.connect()) as con:
            con.executemany("DELETE FROM llm_calls WHERE id = ?", [(i,) for i in row_ids])

    def mark_batched(self, row_ids: list[str], batch_id: str) -> None:
        with closing(self.user_db.connect()) as con:
            con.executemany(
                "UPDATE llm_calls SET batch_id = ? WHERE id = ?", [(batch_id, i) for i in row_ids]
            )

    def prefetch(self, answers: Mapping[str, Prefetch]) -> None:
        """A batch's results: the next call sending exactly that request uses it first."""
        with self._lock:
            self._prefetched.update(answers)

    def _has_prefetched(self, call: PreparedCall) -> bool:
        if not self._prefetched:
            return False
        with self._lock:
            return request_key(call.request()) in self._prefetched

    def settle_unused(self, prefetches: list[Prefetch]) -> None:
        """Settle the rows of batched answers nobody asked for, and forget them."""
        with self._lock:
            unused = [f for f in prefetches if any(v is f for v in self._prefetched.values())]
            self._prefetched = {k: v for k, v in self._prefetched.items() if v not in unused}
        if unused:
            log_event(log, "llm_batch_unused", answers=len(unused))
        with closing(self.user_db.connect()) as con:
            for f in unused:
                if f.response is not None:  # billed, never read
                    u = f.response.usage
                    cost = actual_cost(self.cfg.prices[f.model], u) * f.price_fraction
                    con.execute(
                        "UPDATE llm_calls SET cost_usd = ?, input_tokens = ?, output_tokens = ?,"
                        " cache_read_tokens = ?, cache_write_tokens = ?,"
                        " cache_write_1h_tokens = ?, attempts = 1 WHERE id = ?",
                        (cost, u.input_tokens, u.output_tokens, u.cache_read_tokens,
                         u.cache_write_tokens, u.cache_write_1h_tokens, f.row_id),
                    )  # fmt: skip
                elif f.returned:  # errored: not billed
                    con.execute("UPDATE llm_calls SET cost_usd = 0 WHERE id = ?", (f.row_id,))
                # never returned: the estimate stays (what was billed is unknown)

    def hold(
        self,
        work: Work,
        *,
        purpose: str | None = None,
        run_id: str | None = None,
        ref_kind: str | None = None,
        ref_id: str | None = None,
    ) -> Hold | None:
        """None if `work` may run now; else the ladder's reason, written as one event.

        Callers that skip a whole unit of work (the weekly reflection, a review with no trigger)
        ask this before building any prompt; `complete` asks it for every call.
        """
        if work is Work.REQUESTED:
            return None
        owner = self.user_db.ensure().id
        now = self.clock()
        with closing(self.user_db.connect()) as con:
            held = ladder.check(work, month_to_date(con, owner, now), self.cfg.ladder)
            if held is None:
                return None
            ladder.record_hold(
                con,
                LlmLadderEventRow(
                    id=new_id(),
                    owner_id=owner,
                    step=held.step,
                    month=month_start(now).date(),
                    spent_usd=held.month_usd,
                    threshold_usd=held.threshold_usd,
                    purpose=purpose,
                    run_id=run_id,
                    ref_kind=ref_kind,
                    ref_id=ref_id,
                    note=held.message,
                    created_at=now,
                ),
            )
        log_event(log, "llm_ladder_hold", work=work.value, purpose=purpose, step=held.step.value)
        return held

    def _ask[T: BaseModel](
        self,
        call: PreparedCall,
        schema: type[T],
        rules: GroundingRules,
        tally: _Tally,
        transport: Transport,
    ) -> Completion[T]:
        try:
            return self._attempts(call, schema, rules, tally, transport)
        except BaseException:
            # Something unexpected after a send (an SDK error we don't map, a failed recording
            # write, a bug): the call's row keeps the reserved estimate as its cost, because what
            # was billed is unknown, and the error goes on up.
            if tally.row_id is not None:
                self._settle(call, tally, None)
            raise

    def _attempts[T: BaseModel](
        self,
        call: PreparedCall,
        schema: type[T],
        rules: GroundingRules,
        tally: _Tally,
        transport: Transport,
    ) -> Completion[T]:
        source = source_text(call.inputs, call.context)
        price = self.cfg.prices.get(call.model)
        feedback: tuple[str, str] | None = None
        for attempt in range(1, self.cfg.max_attempts + 1):
            request = call.request(feedback)
            raw = self._prefetched_answer(request, tally) if attempt == 1 else None
            if raw is None:
                budget = self._reserve(price, request, call, tally)
                tally.warned = tally.warned or budget.warn
                if budget.verdict is not Verdict.OK:
                    partial = _grounding(tally, None) if tally.attempts else None
                    reason = _BUDGET_REASONS[budget.verdict]
                    return self._finish(
                        call, tally, None, reason, grounding=partial, message=budget.message
                    )
                if budget.warn:
                    log_event(log, "llm_budget_warning", month_usd=budget.month_usd)
                tally.attempts = attempt
                started = time.perf_counter()
                try:
                    raw = transport.send(request)
                except ModelCallError as exc:
                    tally.pending = 0.0  # a failed request isn't billed
                    return self._finish(
                        call, tally, None, PlainReason.MODEL_ERROR, message=str(exc)
                    )
                finally:
                    tally.latency_s += time.perf_counter() - started
                assert price is not None  # the budget check refuses an unpriced model
                tally.usage = tally.usage + raw.usage
                tally.cost += actual_cost(price, raw.usage)
                tally.pending = 0.0
            else:
                assert price is not None  # it was reserved, so it was priced
                tally.attempts = 1
                tally.usage = tally.usage + raw.usage
                tally.cost += actual_cost(price, raw.usage) * tally.price_fraction
                tally.pending = 0.0
            if raw.stop_reason == "refusal":
                return self._finish(call, tally, None, PlainReason.REFUSAL, message="refused")
            answer, why = parse_answer(raw, schema)
            failed = check(answer, source, rules) if answer is not None else [str(why)]
            if answer is not None and not failed:
                self._to_cache(call, answer, tally.attempts)
                return self._finish(call, tally, answer, None, grounding=_grounding(tally, answer))
            tally.reasons.extend(failed)
            feedback = (raw.text, "\n".join(f"- {r}" for r in failed))
            self._settle(call, tally, None)  # the next reservation counts this attempt's cost
        grounding = _grounding(tally, None)
        message = "; ".join(tally.reasons)
        return self._finish(
            call, tally, None, PlainReason.GROUNDING_FAILED, grounding=grounding, message=message
        )

    def _prefetched_answer(self, request: Request, tally: _Tally) -> RawResponse | None:
        """The batch's answer to exactly this request, adopting its reserved row; None to ask
        live. A result that never came back is charged at its estimate first (billing unknown).
        """
        with self._lock:
            pre = self._prefetched.pop(request_key(request), None)
        if pre is None:
            return None
        tally.row_id, tally.created_at, tally.batch_id = pre.row_id, pre.created_at, pre.batch_id
        tally.price_fraction = pre.price_fraction
        if pre.response is not None:
            return pre.response
        tally.fell_back = True
        if not pre.returned:
            tally.cost += pre.estimate_usd
        return None

    def _from_cache[T: BaseModel](
        self, call: PreparedCall, schema: type[T], rules: GroundingRules, tally: _Tally
    ) -> Completion[T] | None:
        """A stored answer that still passes today's checks, for $0; else None (a miss)."""
        if self.cache is None or self.cfg.mode is LlmMode.RECORD:
            return None  # recording must reach the model, or replay would have nothing
        cached = self.cache.get(call.cache_key)
        if cached is None:
            return None
        try:
            answer = schema.model_validate_json(cached.answer_json)
        except ValidationError:
            return None
        if check(answer, source_text(call.inputs, call.context), rules):
            return None
        tally.cache_hit = True
        grounding = GroundingResult(
            passed=True, attempts=min(max(cached.attempts, 1), 2), reasons=[], fallback=False
        )
        return self._finish(call, tally, answer, None, grounding=grounding)

    def _to_cache(self, call: PreparedCall, answer: BaseModel, attempts: int) -> None:
        if self.cache is None:
            return
        self.cache.put(
            call.cache_key,
            answer_json=answer.model_dump_json(),
            attempts=attempts,
            model=call.model,
            prompt=call.prompt,
            created_at=self.clock(),
        )

    def _finish[T: BaseModel](
        self,
        call: PreparedCall,
        tally: _Tally,
        answer: T | None,
        reason: PlainReason | None,
        *,
        grounding: GroundingResult | None = None,
        message: str | None = None,
    ) -> Completion[T]:
        if reason is not None:
            log_event(log, "llm_plain", purpose=call.purpose, reason=reason.value, detail=message)
        if tally.row_id is not None:
            self._settle(call, tally, grounding)
        elif tally.cache_hit:
            tally.row_id, tally.created_at = new_id(), self.clock()
            with closing(self.user_db.connect()) as con:
                record_call(con, self._row(call, tally, grounding))
        return Completion(
            answer=answer,
            plain_reason=reason,
            grounding=grounding,
            model=call.model,
            prompt_name=call.prompt.name,
            prompt_version=call.prompt.version,
            usage=tally.usage,
            cost_usd=tally.cost,
            cache_hit=tally.cache_hit,
            call_id=tally.row_id,
            budget_warning=tally.warned,
            messages=[message] if message else [],
        )

    def _row(self, call: _Metered, tally: _Tally, grounding: GroundingResult | None) -> LlmCallRow:
        """The call's one `llm_calls` row as it stands: known cost plus any reservation."""
        assert tally.row_id is not None and tally.created_at is not None
        return LlmCallRow(
            id=tally.row_id,
            owner_id=call.owner_id,
            purpose=call.purpose,
            surface=call.surface,
            model_role=call.model_role,
            model=call.model,
            prompt_name=call.prompt.name,
            prompt_version=call.prompt.version,
            input_tokens=tally.usage.input_tokens,
            output_tokens=tally.usage.output_tokens,
            cache_read_tokens=tally.usage.cache_read_tokens,
            cache_write_tokens=tally.usage.cache_write_tokens,
            cost_usd=tally.cost + tally.pending,
            cache_hit=tally.cache_hit,
            grounded=None if grounding is None else grounding.passed,
            attempts=tally.attempts + tally.fell_back,  # a batch that gave no answer was a try
            latency_ms=round(tally.latency_s * 1000),
            run_id=call.run_id,
            ref_kind=call.ref_kind,
            ref_id=call.ref_id,
            created_at=tally.created_at,
            cache_write_1h_tokens=tally.usage.cache_write_1h_tokens,
            batch_id=tally.batch_id,
        )

    def _settle(self, call: _Metered, tally: _Tally, grounding: GroundingResult | None) -> None:
        with closing(self.user_db.connect()) as con:
            update_call(con, self._row(call, tally, grounding))

    def _reserve(
        self,
        price: ModelPrice | None,
        request: Request,
        call: _Metered,
        tally: _Tally,
        price_fraction: float = 1.0,
    ) -> BudgetCheck:
        """Check the caps and, if the request may go, reserve its estimate, in one transaction.

        The reservation is the call's own `llm_calls` row (written on the first send, its cost
        raised by each estimate and settled to the actual cost after each response), so a call
        running in another thread or process sees this one's spend before it is billed. Two calls
        near the cap can't both pass on the same headroom.
        """
        with closing(self.user_db.connect()) as con:
            con.execute("BEGIN IMMEDIATE")
            try:
                month = month_to_date(con, call.owner_id, self.clock())
                run = run_spent(con, call.owner_id, call.run_id) if call.run_id else tally.cost
                budget = check_budget(
                    price=price,
                    request=request,
                    month_usd=month,
                    run_usd=run,
                    monthly_cap=self.cfg.monthly_budget_usd,
                    run_cap=self.cfg.run_budget_usd,
                    warn_fraction=self.cfg.warn_fraction,
                    price_fraction=price_fraction,
                )
                if budget.verdict is Verdict.OK:
                    assert budget.estimate_usd is not None
                    tally.pending = budget.estimate_usd
                    if tally.row_id is None:
                        tally.row_id, tally.created_at = new_id(), self.clock()
                        record_call(con, self._row(call, tally, None))
                    else:
                        update_call(con, self._row(call, tally, None))
                con.execute("COMMIT")
            except BaseException:
                con.execute("ROLLBACK")
                raise
        return budget

    # --- a conversation with tools (WT-70; glint.llm.chat) ------------------------------------

    def converse(
        self,
        *,
        prompt: Prompt,
        messages: Sequence[Mapping[str, Any]],
        tools: Sequence[ToolSpec],
        schema: type[BaseModel],
        model: str,
        effort: ChatEffort | str,
        run_id: str,
        ref_id: str | None = None,
        ref_kind: str = "conversation",
        purpose: str = CHAT_PURPOSE,
    ) -> Round:
        """Ask one round of a conversation, and never a second: the loop is the caller's.

        `prompt.system` is the system prompt, `messages` the conversation so far in the API's own
        shape (assistant turns exactly as earlier rounds returned them), `tools` what the model
        may call, `schema` the final answer's shape. `model` must be one of `chat.models` and
        `effort` one of `chat.efforts` (config/llm.yaml), or the round is refused before anything
        is sent (`ChatRequestError`). `run_id` names the reply the round belongs to and is
        required: the run cap is what bounds a reply's rounds, and a round with no run would be
        a run of its own and never reach it.

        The round is reserved against the monthly cap and, with the caller's `run_id`, the run
        cap, exactly as `complete` reserves, and writes one `llm_calls` row. A cap that stops it
        comes back as `plain_reason`; nothing raises. So does a round that stopped for any
        reason but a tool call or the end of its turn (`glint.llm.chat.stop_outcome`): it is paid
        for and metered, and gives no blocks. It is work a person started, so the spend
        ladder never holds it, and neither the answer cache nor a batch is involved: a round's
        answer depends on a history no cache key holds, and a person is waiting for it.
        Grounding is the caller's too: `Round.text` is checked with `glint.llm.grounding.check`.
        """
        if not run_id:
            raise ChatRequestError("a round needs the run_id of the reply it belongs to")
        if model not in self.cfg.chat_models:
            offered = ", ".join(self.cfg.chat_models) or "none: the chat block is not set"
            raise ChatRequestError(f"model {model!r} is not one of chat.models ({offered})")
        try:
            level = ChatEffort(effort)
        except ValueError:
            raise ChatRequestError(f"effort {effort!r} is not one of Anthropic's levels") from None
        if level not in self.cfg.chat_efforts:
            offered = ", ".join(e.value for e in self.cfg.chat_efforts)
            raise ChatRequestError(f"effort {level.value!r} is not one of chat.efforts ({offered})")
        call = ChatCall(
            purpose=purpose,
            prompt=prompt,
            surface=LlmSurface.RESEARCH,  # the chat is research, not the fund (CHAT.md C2)
            model_role=self.cfg.role_of(model),
            model=model,
            effort=level,
            max_tokens=self._max_tokens(purpose),
            owner_id=self.user_db.ensure().id,
            run_id=run_id,
            ref_kind=ref_kind,
            ref_id=ref_id,
        )
        request = build_chat_request(
            model=model,
            system=prompt.system,
            messages=messages,
            tools=tools,
            schema=schema,
            effort=level,
            max_tokens=call.max_tokens,
            ttl=self.cfg.context_ttl,
        )
        tally = _Tally()
        transport = self.transport
        if transport is None:
            return self._round(call, tally, None, PlainReason.NO_API_KEY, "no ANTHROPIC_API_KEY")
        if not isinstance(transport, ChatTransport):
            raise LlmError(f"{type(transport).__name__} can't hold a conversation (no send_blocks)")
        try:
            return self._one_round(call, request, tally, transport)
        except BaseException:
            # As in `_ask`: after a send, the row keeps the reserved estimate (billing unknown).
            if tally.row_id is not None:
                self._settle(call, tally, None)
            raise

    def _one_round(
        self, call: ChatCall, request: Request, tally: _Tally, transport: ChatTransport
    ) -> Round:
        price = self.cfg.prices.get(call.model)
        budget = self._reserve(price, request, call, tally)
        tally.warned = budget.warn
        if budget.verdict is not Verdict.OK:
            return self._round(call, tally, None, _BUDGET_REASONS[budget.verdict], budget.message)
        if budget.warn:
            log_event(log, "llm_budget_warning", month_usd=budget.month_usd)
        tally.attempts = 1
        started = time.perf_counter()
        try:
            raw = transport.send_blocks(request)
        except ModelCallUncertainError as exc:
            # Lost in transit: it may have been answered and billed, so the estimate is its cost.
            tally.cost, tally.pending = tally.pending, 0.0
            return self._round(call, tally, None, PlainReason.MODEL_ERROR, str(exc))
        except ModelCallError as exc:
            tally.pending = 0.0  # a request the API refused isn't billed
            return self._round(call, tally, None, PlainReason.MODEL_ERROR, str(exc))
        finally:
            tally.latency_s += time.perf_counter() - started
        assert price is not None  # the budget check refuses an unpriced model
        tally.usage = raw.usage
        tally.cost = actual_cost(price, raw.usage)
        tally.pending = 0.0
        reason, message = stop_outcome(
            raw.stop_reason, raw.refusal_category, call.max_tokens, raw.blocks
        )
        return self._round(call, tally, raw, reason, message)

    def _round(
        self,
        call: ChatCall,
        tally: _Tally,
        raw: BlockResponse | None,
        reason: PlainReason | None,
        message: str | None,
    ) -> Round:
        if reason is not None:
            log_event(log, "llm_plain", purpose=call.purpose, reason=reason.value, detail=message)
        if tally.row_id is not None:
            self._settle(call, tally, None)  # `grounded` stays null: the caller grounds the answer
        return Round(
            blocks=list(raw.blocks) if raw is not None and reason is None else [],
            stop_reason=raw.stop_reason if raw is not None else None,
            plain_reason=reason,
            model=call.model,
            effort=call.effort,
            prompt_name=call.prompt.name,
            prompt_version=call.prompt.version,
            usage=tally.usage,
            cost_usd=tally.cost,
            call_id=tally.row_id,
            budget_warning=tally.warned,
            messages=[message] if message else [],
        )

    def _max_tokens(self, purpose: str) -> int:
        try:
            return self.cfg.max_tokens[purpose]
        except KeyError:
            raise ValueError(
                f"no max_tokens for purpose {purpose!r} in config/llm.yaml (principle 8)"
            ) from None


def _grounding(tally: _Tally, answer: BaseModel | None) -> GroundingResult:
    return GroundingResult(
        passed=answer is not None,
        attempts=tally.attempts,
        reasons=list(tally.reasons),
        fallback=answer is None,
    )


_BUDGET_REASONS = {
    Verdict.MONTHLY: PlainReason.MONTHLY_BUDGET,
    Verdict.RUN: PlainReason.RUN_BUDGET,
    Verdict.UNPRICED: PlainReason.UNPRICED,
}
