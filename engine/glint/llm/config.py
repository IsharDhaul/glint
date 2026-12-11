"""The gateway's settings: `config/llm.yaml` plus the `GLINT_LLM_*` overrides (PLAN.md §4.8).

Defaults and thresholds live in the YAML (principle 8). Environment variables only override them:
`GLINT_LLM_MODEL` / `GLINT_LLM_FAST_MODEL` replace a role's model, the budget variables replace the
caps. A model with no price in the YAML can't be estimated, so the gateway refuses to call it.

A purpose may name its own model (`models.by_purpose`, WT-68); a purpose not named uses its role's.
The environment overrides replace the role defaults only: a purpose named in the YAML keeps its
model, because it was chosen for that purpose (docs/decisions/WT-68.md).
"""

from dataclasses import dataclass
from datetime import time
from pathlib import Path
from typing import Literal

from glint.contracts.config import LlmConfig, ModelPrice, load_llm
from glint.contracts.enums import ChatEffort, LlmMode, ModelRole
from glint.core.settings import Settings
from glint.llm.ladder import Thresholds


@dataclass(frozen=True)
class GatewayConfig:
    models: dict[ModelRole, str]
    by_purpose: dict[str, str]
    prices: dict[str, ModelPrice]
    monthly_budget_usd: float
    run_budget_usd: float
    warn_fraction: float
    max_attempts: int
    verdict_phrases: tuple[str, ...]
    max_tokens: dict[str, int]
    context_ttl: Literal["5m", "1h"]
    ladder: Thresholds
    batch_price_fraction: float | None  # share of list price a batched call pays (WT-68)
    batch_purposes: tuple[str, ...]  # purposes that may batch (NEBULA.md N7)
    batch_deadline: time | None  # New York time: results not back by then are asked live
    batch_poll_seconds: int | None
    mode: LlmMode
    cache_dir: Path
    api_key: str | None
    # Nebula's chat (the `chat` block; WT-70): the models and efforts a conversation may ask for.
    # Empty: the chat is not set up, and `Gateway.converse` refuses every round.
    chat_models: tuple[str, ...] = ()
    chat_efforts: tuple[ChatEffort, ...] = ()

    @classmethod
    def resolve(cls, settings: Settings, llm: LlmConfig | None = None) -> "GatewayConfig":
        cfg = llm or load_llm()
        models = cfg.models.roles()
        if settings.llm_model:
            models[ModelRole.REASONING] = settings.llm_model
        if settings.llm_fast_model:
            models[ModelRole.FAST] = settings.llm_fast_model
        return cls(
            models=models,
            by_purpose=dict(cfg.models.by_purpose),
            prices=dict(cfg.prices),
            monthly_budget_usd=settings.llm_monthly_budget_usd or cfg.budget.monthly_usd,
            run_budget_usd=settings.llm_run_budget_usd or cfg.budget.run_usd,
            warn_fraction=cfg.budget.warn_fraction,
            max_attempts=cfg.retry.max_attempts,
            verdict_phrases=tuple(cfg.verdict_phrases),
            max_tokens=dict(cfg.max_tokens),
            context_ttl=cfg.cache.context_ttl,
            ladder=Thresholds(cfg.ladder.reduce_usd, cfg.ladder.essential_usd),
            batch_price_fraction=cfg.batch.price_fraction,
            batch_purposes=tuple(cfg.batch.purposes),
            batch_deadline=cfg.batch.deadline,
            batch_poll_seconds=cfg.batch.poll_seconds,
            mode=LlmMode(settings.llm_mode),
            cache_dir=settings.llm_cache_dir,
            api_key=settings.anthropic_api_key,
            chat_models=tuple(m.id for m in cfg.chat.models) if cfg.chat else (),
            chat_efforts=tuple(cfg.chat.efforts) if cfg.chat else (),
        )

    def model_for(self, role: ModelRole, purpose: str | None = None) -> str:
        """The purpose's own model if config names one, else the role's."""
        if purpose is not None and purpose in self.by_purpose:
            return self.by_purpose[purpose]
        return self.models[role]

    def role_of(self, model: str) -> ModelRole:
        """The role a model chosen by id is metered under: `fast` if it is the fast role's model,
        else `reasoning` (a chat picks its model by id, and `llm_calls.model_role` needs one)."""
        return ModelRole.FAST if model == self.models[ModelRole.FAST] else ModelRole.REASONING

    @property
    def model_available(self) -> bool:
        """A call can reach a model: a key for live/record, or recordings in replay."""
        return self.mode is LlmMode.REPLAY or self.api_key is not None
