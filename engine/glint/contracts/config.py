"""Models and loaders for the config files added after v0.1.0 (PLAN.md §4.8; skeletons by WT-18).

Every threshold lives in these files, never in code (principle 8). A `null` value means "not set
yet": the owning worktree sets it, with a decision line, before any code reads it.
"""

from datetime import date
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

from glint.contracts.enums import ModelRole
from glint.contracts.fund import MandateLimits, ScorecardSettings
from glint.core.settings import REPO_ROOT

CONFIG_DIR = REPO_ROOT / "config"


class _Config(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


# --- config/llm.yaml (WT-21) --------------------------------------------------------------------


class ModelPrice(_Config):
    input_per_mtok: float = Field(ge=0)
    output_per_mtok: float = Field(ge=0)
    cache_read_per_mtok: float | None = Field(default=None, ge=0)
    cache_write_per_mtok: float | None = Field(default=None, ge=0)
    max_prompt_tokens: int | None = Field(default=None, gt=0)
    checked: date


class LlmBudget(_Config):
    monthly_usd: float = Field(gt=0)
    run_usd: float = Field(gt=0)
    warn_fraction: float = Field(gt=0, lt=1)

    @model_validator(mode="after")
    def _run_within_month(self) -> "LlmBudget":
        if self.run_usd > self.monthly_usd:
            raise ValueError("the per-run budget can't exceed the monthly budget")
        return self


class LlmRetry(_Config):
    max_attempts: int = Field(ge=1, le=2, description="One retry carrying the reason, at most")


class LlmConfig(_Config):
    version: int
    models: dict[ModelRole, str]
    prices: dict[str, ModelPrice]
    budget: LlmBudget
    retry: LlmRetry
    verdict_phrases: list[str]
    max_tokens: dict[str, int]

    @model_validator(mode="after")
    def _roles_priced(self) -> "LlmConfig":
        missing = set(ModelRole) - set(self.models)
        if missing:
            raise ValueError(f"no model for roles {sorted(missing)}")
        unpriced = {m for m in self.models.values() if m not in self.prices}
        if unpriced:
            raise ValueError(f"no price for {sorted(unpriced)}")
        return self


# --- config/mandate.yaml (WT-22) ----------------------------------------------------------------


class MandateConfig(_Config):
    version: int
    starting_capital: float = Field(gt=0)
    mandate: MandateLimits


# --- config/valuation.yaml (WT-25) --------------------------------------------------------------


class Range(_Config):
    default: float | None
    min: float | None
    max: float | None

    @model_validator(mode="after")
    def _ordered(self) -> "Range":
        lo, hi, d = self.min, self.max, self.default
        if lo is not None and hi is not None and lo > hi:
            raise ValueError(f"min {lo} > max {hi}")
        if d is not None and ((lo is not None and d < lo) or (hi is not None and d > hi)):
            raise ValueError(f"default {d} outside [{lo}, {hi}]")
        return self


class DcfConfig(_Config):
    explicit_years: int | None = Field(gt=0)
    growth: Range
    discount_rate: Range
    terminal_growth: Range
    min_discount_minus_terminal: float | None = Field(gt=0)


class PeerConfig(_Config):
    min_peers: int | None = Field(gt=0)
    size_band: float | None = Field(gt=1)
    metrics: list[str] = Field(min_length=1, description="Metric registry ids")


class ValuationConfig(_Config):
    version: int
    dcf: DcfConfig
    peers: PeerConfig


# --- config/stress.yaml (WT-28) -----------------------------------------------------------------


class StressConfig(_Config):
    version: int
    min_history_calls: int = Field(gt=0)
    agent_visible: Literal[False] = Field(description="Must stay false (PLAN.md D9)")
    features: dict[str, bool]


# --- config/agents.yaml (WT-33, WT-35) ----------------------------------------------------------


class DebateConfig(_Config):
    max_turns: int | None = Field(gt=0)
    max_revisions: int = Field(ge=0)
    max_proposals_per_day: int | None = Field(gt=0)
    correlation_sessions: int = Field(gt=1)


class AutonomyGate(_Config):
    min_days_since_first_decision: int = Field(gt=0)
    min_reviewed_decisions: int = Field(gt=0)
    reviewed_horizon_days: int = Field(gt=0)


class AbstainConfig(_Config):
    """When code turns an analyst's answer into no action (WT-64, NEBULA.md N3)."""

    min_p_thesis: float | None = Field(
        ge=0, le=1, description="Below this `p_thesis` the answer becomes no action"
    )


class AgentsConfig(_Config):
    version: int
    debate: DebateConfig
    review_horizons_days: list[int] = Field(min_length=1)
    abstain: AbstainConfig
    autonomy_gate: AutonomyGate

    @model_validator(mode="after")
    def _gate_uses_a_review_horizon(self) -> "AgentsConfig":
        if self.autonomy_gate.reviewed_horizon_days not in self.review_horizons_days:
            raise ValueError("the autonomy gate must count a configured review horizon")
        return self


# --- config/scorecard.yaml (WT-63) -------------------------------------------------------------


class ScorecardConfig(_Config):
    version: int
    scorecard: ScorecardSettings


# --- config/lexicons/*.yaml (WT-28) -------------------------------------------------------------


class Lexicon(_Config):
    version: int
    name: str
    words: list[str]


# --- Loaders ------------------------------------------------------------------------------------


def _read(path: Path) -> object:
    return yaml.safe_load(path.read_text())


def load_llm(path: Path = CONFIG_DIR / "llm.yaml") -> LlmConfig:
    return LlmConfig.model_validate(_read(path))


def load_mandate(path: Path = CONFIG_DIR / "mandate.yaml") -> MandateConfig:
    return MandateConfig.model_validate(_read(path))


def load_valuation(path: Path = CONFIG_DIR / "valuation.yaml") -> ValuationConfig:
    return ValuationConfig.model_validate(_read(path))


def load_stress(path: Path = CONFIG_DIR / "stress.yaml") -> StressConfig:
    return StressConfig.model_validate(_read(path))


def load_agents(path: Path = CONFIG_DIR / "agents.yaml") -> AgentsConfig:
    return AgentsConfig.model_validate(_read(path))


def load_scorecard(path: Path = CONFIG_DIR / "scorecard.yaml") -> ScorecardConfig:
    return ScorecardConfig.model_validate(_read(path))


def load_lexicons(folder: Path = CONFIG_DIR / "lexicons") -> dict[str, Lexicon]:
    lexicons = [Lexicon.model_validate(_read(p)) for p in sorted(folder.glob("*.yaml"))]
    return {lex.name: lex for lex in lexicons}
