"""A model per purpose (WT-68 step 1): routing, the environment overrides, prices per model."""

from dataclasses import replace
from pathlib import Path

import pytest

from glint.contracts.config import load_llm
from glint.contracts.enums import LlmSurface, ModelRole
from glint.llm.budget import estimate_cost
from glint.llm.client import Gateway, PlainReason, build_request
from glint.llm.config import GatewayConfig
from glint.llm.transport import RawResponse, ReplayTransport, Usage, write_recording
from glint.user.db import UserDatabase
from tests.conftest import make_settings
from tests.llm.conftest import NOW, PROMPT, PURPOSE, Note

INPUTS = {"company": "Examplar Corp", "revenue": "$1.24B"}
GOOD = '{"note": "Revenue was $1.24B.", "conviction": 0.6}'


def test_config_puts_the_pm_and_the_reflection_on_opus() -> None:
    cfg = GatewayConfig.resolve(make_settings())
    assert cfg.model_for(ModelRole.REASONING, "agent_pm") == "claude-opus-5-5"
    assert cfg.model_for(ModelRole.REASONING, "reflection") == "claude-opus-5-5"
    # every other purpose keeps its role's model (NEBULA.md N8)
    for purpose in ("agent_analyst", "agent_risk", "research_section", "pitch_section"):
        assert cfg.model_for(ModelRole.REASONING, purpose) == "claude-sonnet-5-5"
    for purpose in ("call_classifier", "evidence_guidance"):
        assert cfg.model_for(ModelRole.FAST, purpose) == "claude-haiku-5-5"
    assert cfg.model_for(ModelRole.REASONING) == "claude-sonnet-5-5"


def test_env_overrides_replace_role_defaults_not_named_purposes() -> None:
    cfg = GatewayConfig.resolve(make_settings(llm_model="claude-fable-5-2"))
    assert cfg.model_for(ModelRole.REASONING, "agent_analyst") == "claude-fable-5-2"
    assert cfg.model_for(ModelRole.REASONING, "agent_pm") == "claude-opus-5-5"


def test_opus_prices_were_checked() -> None:
    p = load_llm().prices["claude-opus-5-5"]
    assert (p.input_per_mtok, p.output_per_mtok) == (4.0, 20.0)
    assert (p.cache_read_per_mtok, p.cache_write_per_mtok, p.cache_write_1h_per_mtok) == (
        0.20,
        5.0,
        8.0,
    )
    assert str(p.checked) == "2026-12-10"


def test_a_purpose_routed_call_goes_to_its_model_and_is_priced_at_its_rates(
    cfg: GatewayConfig, recordings: Path, user_db: UserDatabase
) -> None:
    usage = Usage(1_000, 100)
    request = build_request(
        model="claude-opus-5-5",
        prompt=PROMPT,
        inputs=INPUTS,
        context=None,
        schema=Note,
        max_tokens=cfg.max_tokens[PURPOSE],
    )
    answer = RawResponse(model="claude-opus-5-5", text=GOOD, stop_reason="end_turn", usage=usage)
    write_recording(recordings, request, answer, note="planted by a test")
    routed = replace(cfg, by_purpose={PURPOSE: "claude-opus-5-5"})
    gw = Gateway(routed, ReplayTransport(recordings), user_db, clock=lambda: NOW)
    result = gw.complete(
        purpose=PURPOSE,
        prompt=PROMPT,
        inputs=INPUTS,
        schema=Note,
        model_role=ModelRole.REASONING,
        surface=LlmSurface.FUND,
    )
    assert result.ok and result.model == "claude-opus-5-5"
    assert result.cost_usd == pytest.approx((1_000 * 4 + 100 * 20) / 1e6)


def test_an_unpriced_purpose_model_is_refused(
    cfg: GatewayConfig, recordings: Path, user_db: UserDatabase
) -> None:
    routed = replace(cfg, by_purpose={PURPOSE: "claude-unpriced-9"})
    gw = Gateway(routed, ReplayTransport(recordings), user_db, clock=lambda: NOW)
    result = gw.complete(
        purpose=PURPOSE,
        prompt=PROMPT,
        inputs=INPUTS,
        schema=Note,
        model_role=ModelRole.REASONING,
        surface=LlmSurface.FUND,
    )
    assert result.plain_reason is PlainReason.UNPRICED


def test_the_estimate_uses_each_models_own_prices(cfg: GatewayConfig) -> None:
    def est(model: str) -> float:
        req = build_request(
            model=model,
            prompt=PROMPT,
            inputs=INPUTS,
            context=None,
            schema=Note,
            max_tokens=1_000,
        )
        value = estimate_cost(cfg.prices[model], req)
        assert value is not None
        return value

    # same request, so the ratio is the price ratio: Opus is exactly twice Sonnet on every rate
    assert est("claude-opus-5-5") == pytest.approx(2 * est("claude-sonnet-5-5"))
