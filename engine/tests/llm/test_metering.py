"""Metering: every call writes exactly one `llm_calls` row; nothing sent writes none."""

import json
from contextlib import closing
from dataclasses import replace

import pytest

from glint.contracts.config import load_llm
from glint.contracts.enums import LlmSurface, ModelRole
from glint.contracts.user import LlmCallRow
from glint.llm.budget import month_to_date
from glint.llm.client import Completion, Gateway, PlainReason
from glint.llm.config import GatewayConfig
from glint.llm.metering import read_calls
from glint.llm.transport import ModelCallError, RawResponse, Request, Usage
from glint.user.db import UserDatabase
from tests.llm.conftest import NOW, PROMPT, PURPOSE, Note, Planter

INPUTS = {"company": "Example Corp", "revenue": "$1.24B"}
GOOD = json.dumps({"note": "Revenue was $1.24B.", "conviction": 0.5})
SONNET = load_llm().prices["claude-sonnet-5-5"]


def ask(gateway: Gateway, **kw: str) -> Completion[Note]:
    return gateway.complete(
        purpose=PURPOSE,
        prompt=PROMPT,
        inputs=INPUTS,
        schema=Note,
        model_role=ModelRole.REASONING,
        surface=LlmSurface.FUND,
        **kw,  # pyright: ignore[reportArgumentType]
    )


def calls(db: UserDatabase) -> list[LlmCallRow]:
    with closing(db.connect()) as con:
        return read_calls(con, db.ensure().id)


def test_a_grounded_call_writes_one_full_row(
    gateway: Gateway, user_db: UserDatabase, plant: Planter
) -> None:
    usage = Usage(
        input_tokens=1_200, output_tokens=300, cache_read_tokens=4_000, cache_write_tokens=600
    )
    plant(GOOD, inputs=INPUTS, usage=usage)
    result = ask(gateway, run_id="run-7", ref_kind="research_report", ref_id="r-1")
    [row] = calls(user_db)
    assert row.id == result.call_id
    assert (row.purpose, row.surface, row.model_role) == (PURPOSE, "fund", "reasoning")
    assert (row.model, row.prompt_name, row.prompt_version) == (
        "claude-sonnet-5-5",
        "test_note",
        "1",
    )
    assert (row.input_tokens, row.output_tokens) == (1_200, 300)
    assert (row.cache_read_tokens, row.cache_write_tokens) == (4_000, 600)
    # 1,200×$2 + 300×$10 + 4,000×$0.10 + 600×$2.50, per million tokens.
    assert row.cost_usd == pytest.approx(0.0024 + 0.003 + 0.0004 + 0.0015)
    assert row.cost_usd == pytest.approx(result.cost_usd)
    assert row.grounded is True and row.attempts == 1 and not row.cache_hit
    assert (row.run_id, row.ref_kind, row.ref_id) == ("run-7", "research_report", "r-1")
    assert row.created_at == NOW


def test_a_retried_fallback_is_one_row_with_both_attempts(
    gateway: Gateway, user_db: UserDatabase, plant: Planter
) -> None:
    bad = '{"note": "no conviction"}'
    why = "- the answer doesn't match the schema at conviction: Field required"
    plant(bad, inputs=INPUTS)
    plant(bad, inputs=INPUTS, retry_of=(bad, why))
    result = ask(gateway)
    assert result.plain_reason is PlainReason.GROUNDING_FAILED
    [row] = calls(user_db)
    assert row.attempts == 2 and row.grounded is False
    assert row.input_tokens == 2_000 and row.output_tokens == 200


def test_a_refusal_is_one_row_without_a_grounding_result(
    gateway: Gateway, user_db: UserDatabase, plant: Planter
) -> None:
    plant("", inputs=INPUTS, stop_reason="refusal")
    ask(gateway)
    [row] = calls(user_db)
    assert row.grounded is None and row.attempts == 1 and row.cost_usd > 0


def test_an_api_error_is_one_row_at_no_cost(cfg: GatewayConfig, user_db: UserDatabase) -> None:
    class Failing:
        def send(self, request: Request) -> RawResponse:
            raise ModelCallError("API 529: overloaded")

    ask(Gateway(cfg, Failing(), user_db, clock=lambda: NOW))
    [row] = calls(user_db)
    assert row.attempts == 1 and row.cost_usd == 0 and row.grounded is None


def test_nothing_sent_writes_no_row(cfg: GatewayConfig, user_db: UserDatabase) -> None:
    assert ask(Gateway(cfg, None, user_db)).plain_reason is PlainReason.NO_API_KEY
    broke = replace(cfg, monthly_budget_usd=0.000001)
    assert ask(Gateway(broke, None, user_db)).call_id is None
    assert calls(user_db) == []


def test_rows_are_what_the_budget_counts(
    gateway: Gateway, user_db: UserDatabase, plant: Planter
) -> None:
    plant(GOOD, inputs=INPUTS)
    first, second = ask(gateway), ask(gateway)
    assert len(calls(user_db)) == 2
    with closing(user_db.connect()) as con:
        spent = month_to_date(con, user_db.ensure().id, NOW)
    assert spent == pytest.approx(first.cost_usd + second.cost_usd)
