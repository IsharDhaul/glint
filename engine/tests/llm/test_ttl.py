"""The one-hour cache (WT-68 step 2): the TTL option, its price, and hit rates in usage."""

from contextlib import closing
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from glint.contracts.config import load_llm
from glint.contracts.enums import LlmSurface, ModelRole
from glint.contracts.user import LlmCallRow
from glint.llm.budget import actual_cost, cache_ttls, estimate_cost, estimate_input_tokens
from glint.llm.client import Gateway, build_request
from glint.llm.config import GatewayConfig
from glint.llm.transport import (
    AnthropicTransport,
    RawResponse,
    ReplayTransport,
    Usage,
    write_recording,
)
from glint.llm.usage import prompt_cache
from glint.user.db import UserDatabase
from tests.llm.conftest import NOW, PROMPT, PURPOSE, Note

INPUTS = {"company": "Examplar Corp", "revenue": "$1.24B"}
CONTEXT = {"digest": "Examplar Corp makes widgets."}
GOOD = '{"note": "Revenue was $1.24B.", "conviction": 0.6}'
SONNET = load_llm().prices["claude-sonnet-5-5"]


def req(ttl: Any = "5m", context: dict[str, str] | None = CONTEXT) -> dict[str, Any]:
    return build_request(
        model="claude-sonnet-5-5",
        prompt=PROMPT,
        inputs=INPUTS,
        context=context,
        schema=Note,
        max_tokens=1_000,
        ttl=ttl,
    )


def test_five_minutes_sends_the_bare_breakpoint_so_old_recordings_still_match() -> None:
    body = req()
    assert body["messages"][0]["content"][0]["cache_control"] == {"type": "ephemeral"}
    assert cache_ttls(body) == {"5m"}
    assert body == build_request(
        model="claude-sonnet-5-5",
        prompt=PROMPT,
        inputs=INPUTS,
        context=CONTEXT,
        schema=Note,
        max_tokens=1_000,
    )


def test_one_hour_marks_the_shared_context_or_the_system_prompt() -> None:
    with_context = req("1h")
    assert with_context["messages"][0]["content"][0]["cache_control"] == {
        "type": "ephemeral",
        "ttl": "1h",
    }
    assert "cache_control" not in with_context["messages"][0]["content"][1]  # inputs vary
    bare = req("1h", context=None)
    assert bare["system"][-1]["cache_control"] == {"type": "ephemeral", "ttl": "1h"}
    assert cache_ttls(with_context) == cache_ttls(bare) == {"1h"}


def test_the_estimate_prices_a_one_hour_prompt_at_the_one_hour_write() -> None:
    five, hour = estimate_cost(SONNET, req()), estimate_cost(SONNET, req("1h"))
    assert five is not None and hour is not None
    out = 1_000 * SONNET.output_per_mtok / 1e6
    # the prompt is priced at the dearer write: $2.50 a million for 5 minutes, $4.00 for an hour
    assert five == pytest.approx(estimate_input_tokens(req()) * 2.50 / 1e6 + out)
    assert hour == pytest.approx(estimate_input_tokens(req("1h")) * 4.00 / 1e6 + out)
    no_hour = SONNET.model_copy(update={"cache_write_1h_per_mtok": None})
    assert estimate_cost(no_hour, req("1h")) is None  # unpriced: refused, never guessed
    assert estimate_cost(no_hour, req()) is not None


def test_actual_cost_prices_each_ttls_share() -> None:
    usage = Usage(100, 10, cache_read_tokens=1_000, cache_write_tokens=3_000,
                  cache_write_1h_tokens=2_000)  # fmt: skip
    expected = (100 * 2 + 10 * 10 + 1_000 * 0.10 + 1_000 * 2.50 + 2_000 * 4.00) / 1e6
    assert actual_cost(SONNET, usage) == pytest.approx(expected)
    no_hour = SONNET.model_copy(update={"cache_write_1h_per_mtok": None})
    with pytest.raises(ValueError, match="one-hour"):
        actual_cost(no_hour, usage)
    assert (usage + usage).cache_write_1h_tokens == 4_000


def test_config_keeps_five_minutes_for_the_live_room() -> None:
    assert load_llm().cache.context_ttl == "5m"


def test_a_one_hour_call_is_metered_with_its_share_and_counted_in_the_hit_rate(
    cfg: GatewayConfig, recordings: Path, user_db: UserDatabase
) -> None:
    hour = replace(cfg, context_ttl="1h")
    first = Usage(50, 20, cache_write_tokens=900, cache_write_1h_tokens=900)
    request = build_request(
        model="claude-sonnet-5-5",
        prompt=PROMPT,
        inputs=INPUTS,
        context=CONTEXT,
        schema=Note,
        max_tokens=cfg.max_tokens[PURPOSE],
        ttl="1h",
    )
    answer = RawResponse(model="claude-sonnet-5-5", text=GOOD, stop_reason="end_turn", usage=first)
    write_recording(recordings, request, answer, note="planted by a test")
    gw = Gateway(hour, ReplayTransport(recordings), user_db, clock=lambda: NOW)
    result = gw.complete(
        purpose=PURPOSE,
        prompt=PROMPT,
        inputs=INPUTS,
        schema=Note,
        model_role=ModelRole.REASONING,
        surface=LlmSurface.FUND,
        context=CONTEXT,
    )
    assert result.ok
    assert result.cost_usd == pytest.approx((50 * 2 + 20 * 10 + 900 * 4.0) / 1e6)
    with closing(user_db.connect()) as con:
        row = LlmCallRow.model_validate(dict(con.execute("SELECT * FROM llm_calls").fetchone()))
        assert (row.cache_write_tokens, row.cache_write_1h_tokens, row.batch_id) == (900, 900, None)
        pc = prompt_cache(con, row.owner_id, NOW)
    assert (pc.prompt_tokens, pc.read_tokens, pc.write_1h_tokens) == (950, 0, 900)
    assert pc.hit_rate == 0.0


def test_the_live_transport_reads_the_one_hour_share() -> None:
    usage = SimpleNamespace(
        input_tokens=10,
        output_tokens=5,
        cache_read_input_tokens=7,
        cache_creation_input_tokens=300,
        cache_creation=SimpleNamespace(
            ephemeral_1h_input_tokens=200, ephemeral_5m_input_tokens=100
        ),
    )
    msg = SimpleNamespace(model="m", content=[], stop_reason="end_turn", usage=usage)

    def create(**_: object) -> SimpleNamespace:
        return msg

    t = AnthropicTransport("sk-test")
    t._client = SimpleNamespace(  # pyright: ignore[reportPrivateUsage, reportAttributeAccessIssue]
        messages=SimpleNamespace(create=create)
    )
    got = t.send({"model": "m"}).usage
    assert (got.cache_write_tokens, got.cache_write_1h_tokens, got.cache_read_tokens) == (
        300,
        200,
        7,
    )
