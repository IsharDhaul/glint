"""`Gateway.complete`: the one way any Glint code asks a model for anything (PLAN.md §4.5).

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
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ValidationError

from glint.contracts.enums import LlmMode, LlmSurface, ModelRole
from glint.contracts.llm import GroundingResult
from glint.core.log import get_logger, log_event
from glint.llm.config import GatewayConfig
from glint.llm.grounding import GroundingRules, TickerResolver, check, numeric_inputs
from glint.llm.prompts import Prompt
from glint.llm.transport import (
    ZERO_USAGE,
    AnthropicTransport,
    ModelCallError,
    RawResponse,
    ReplayTransport,
    Request,
    Transport,
    Usage,
    canonical,
    output_schema,
)

log = get_logger("glint.llm")


class PlainReason(StrEnum):
    """Why an answer was replaced by the plain view. Callers show it ("the model is off: …")."""

    NO_API_KEY = "no_api_key"
    MONTHLY_BUDGET = "monthly_budget"
    RUN_BUDGET = "run_budget"
    UNPRICED = "unpriced"  # no price in config/llm.yaml for this model or prompt size
    REFUSAL = "refusal"
    MODEL_ERROR = "model_error"
    GROUNDING_FAILED = "grounding_failed"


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
) -> Request:
    """The exact body sent to `messages.create`. Pure: the same arguments give the same bytes."""
    content: list[dict[str, Any]] = []
    system: list[dict[str, Any]] = [{"type": "text", "text": prompt.system}]
    if context:
        content.append(
            {
                "type": "text",
                "text": render_inputs("context", context),
                "cache_control": {"type": "ephemeral"},
            }
        )
    else:
        system[-1]["cache_control"] = {"type": "ephemeral"}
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


def default_transport(cfg: GatewayConfig, suite_dir: Any = None) -> Transport | None:
    """Live needs a key; replay needs a folder of recordings. None: no model is reachable."""
    if cfg.mode is LlmMode.REPLAY:
        if suite_dir is None:
            raise ValueError("replay mode needs a recordings folder")
        return ReplayTransport(suite_dir)
    if cfg.api_key is None:
        return None
    return AnthropicTransport(cfg.api_key)


class Gateway:
    def __init__(
        self,
        cfg: GatewayConfig,
        transport: Transport | None,
        *,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self.cfg = cfg
        self.transport = transport
        self.clock = clock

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
    ) -> Completion[T]:
        """Ask once, check the answer, retry once with the reasons, else the plain view.

        `tickers` resolves a ticker through the build's search index (grounding rejects any it
        can't resolve). On the tool surface, `inputs` and `context` may hold no raw numbers.
        """
        model = self.cfg.model_for(model_role)
        max_tokens = self._max_tokens(purpose)
        if surface is LlmSurface.TOOL:
            sent = numeric_inputs({"inputs": inputs, "context": context or {}})
            if sent:
                raise ValueError(f"the tool surface sends no company numbers; got {sent}")
        rules = GroundingRules(surface, self.cfg.verdict_phrases, tickers)
        source = source_text(inputs, context)

        def plain(
            reason: PlainReason, message: str, grounding: GroundingResult | None = None
        ) -> Completion[T]:
            log_event(log, "llm_plain", purpose=purpose, reason=reason.value, detail=message)
            return Completion(
                answer=None,
                plain_reason=reason,
                grounding=grounding,
                model=model,
                prompt_name=prompt.name,
                prompt_version=prompt.version,
                usage=usage,
                cost_usd=0.0,
                cache_hit=False,
                call_id=None,
                messages=[message],
            )

        usage = ZERO_USAGE
        if self.transport is None:
            return plain(PlainReason.NO_API_KEY, "no ANTHROPIC_API_KEY: the model is off")

        reasons: list[str] = []
        feedback: tuple[str, str] | None = None
        answer: T | None = None
        attempts = 0
        for attempt in range(1, self.cfg.max_attempts + 1):
            attempts = attempt
            request = build_request(
                model=model,
                prompt=prompt,
                inputs=inputs,
                context=context,
                schema=schema,
                max_tokens=max_tokens,
                retry_feedback=feedback,
            )
            try:
                raw = self.transport.send(request)
            except ModelCallError as exc:
                return plain(PlainReason.MODEL_ERROR, str(exc))
            usage = usage + raw.usage
            if raw.stop_reason == "refusal":
                return plain(PlainReason.REFUSAL, "the model declined to answer")
            answer, why = parse_answer(raw, schema)
            failed = [why] if why is not None else []
            if answer is not None:
                failed = check(answer, source, rules)
                if not failed:
                    break
                answer = None
            reasons.extend(failed)
            feedback = (raw.text, "\n".join(f"- {r}" for r in failed))
        grounding = GroundingResult(
            passed=answer is not None,
            attempts=attempts,
            reasons=reasons,
            fallback=answer is None,
        )
        return Completion(
            answer=answer,
            plain_reason=None if answer is not None else PlainReason.GROUNDING_FAILED,
            grounding=grounding,
            model=model,
            prompt_name=prompt.name,
            prompt_version=prompt.version,
            usage=usage,
            cost_usd=0.0,
            cache_hit=False,
            call_id=None,
        )

    def _max_tokens(self, purpose: str) -> int:
        try:
            return self.cfg.max_tokens[purpose]
        except KeyError:
            raise ValueError(
                f"no max_tokens for purpose {purpose!r} in config/llm.yaml (principle 8)"
            ) from None


__all__ = ["Completion", "Gateway", "PlainReason", "build_request", "canonical"]
