"""The gateway's settings: `config/llm.yaml` plus the `GLINT_LLM_*` overrides (PLAN.md §4.8).

Defaults and thresholds live in the YAML (principle 8). Environment variables only override them:
`GLINT_LLM_MODEL` / `GLINT_LLM_FAST_MODEL` replace a role's model, the budget variables replace the
caps. A model with no price in the YAML can't be estimated, so the gateway refuses to call it.
"""

from dataclasses import dataclass
from pathlib import Path

from glint.contracts.config import LlmConfig, ModelPrice, load_llm
from glint.contracts.enums import LlmMode, ModelRole
from glint.core.settings import Settings


@dataclass(frozen=True)
class GatewayConfig:
    models: dict[ModelRole, str]
    prices: dict[str, ModelPrice]
    monthly_budget_usd: float
    run_budget_usd: float
    warn_fraction: float
    max_attempts: int
    verdict_phrases: tuple[str, ...]
    max_tokens: dict[str, int]
    mode: LlmMode
    cache_dir: Path
    api_key: str | None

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
            prices=dict(cfg.prices),
            monthly_budget_usd=settings.llm_monthly_budget_usd or cfg.budget.monthly_usd,
            run_budget_usd=settings.llm_run_budget_usd or cfg.budget.run_usd,
            warn_fraction=cfg.budget.warn_fraction,
            max_attempts=cfg.retry.max_attempts,
            verdict_phrases=tuple(cfg.verdict_phrases),
            max_tokens=dict(cfg.max_tokens),
            mode=LlmMode(settings.llm_mode),
            cache_dir=settings.llm_cache_dir,
            api_key=settings.anthropic_api_key,
        )

    def model_for(self, role: ModelRole) -> str:
        return self.models[role]

    @property
    def model_available(self) -> bool:
        """A call can reach a model: a key for live/record, or recordings in replay."""
        return self.mode is LlmMode.REPLAY or self.api_key is not None
