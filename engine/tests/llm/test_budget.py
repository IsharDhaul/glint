"""The budget: refused before sending at the monthly or per-run cap, warned at 80% (D10, D22)."""

import json
from contextlib import closing
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

import pytest

from glint.contracts.config import ModelPrice, load_llm
from glint.contracts.enums import LlmSurface, ModelRole
from glint.llm.budget import (
    BudgetCheck,
    Verdict,
    actual_cost,
    check_budget,
    estimate_cost,
    estimate_input_tokens,
    month_start,
)
from glint.llm.client import Completion, Gateway, PlainReason, build_request
from glint.llm.config import GatewayConfig
from glint.llm.transport import RawResponse, ReplayTransport, Request, Usage
from glint.user.db import UserDatabase, new_id
from tests.conftest import make_settings
from tests.llm.conftest import NOW, PROMPT, PURPOSE, Note, Planter

INPUTS = {"company": "Example Corp", "revenue": "$1.24B"}
GOOD = json.dumps({"note": "Revenue was $1.24B.", "conviction": 0.5})
SONNET = load_llm().prices["claude-sonnet-5-5"]
HAIKU = load_llm().prices["claude-haiku-5-5"]


class Spy:
    """A transport that counts what reaches it."""

    def __init__(self, inner: ReplayTransport) -> None:
        self.inner = inner
        self.sent: list[Request] = []

    def send(self, request: Request) -> RawResponse:
        self.sent.append(request)
        return self.inner.send(request)


def spend(db: UserDatabase, cost: float, *, at: datetime = NOW, run_id: str | None = None) -> None:
    """A past call that cost `cost` dollars, as the metering step writes it."""
    owner = db.ensure().id
    with closing(db.connect()) as con:
        con.execute(
            "INSERT INTO llm_calls (id, owner_id, purpose, surface, model_role, model,"
            " prompt_name, prompt_version, input_tokens, output_tokens, cost_usd, cache_hit,"
            " grounded, attempts, latency_ms, run_id, created_at)"
            " VALUES (?, ?, 'earlier', 'fund', 'reasoning', 'claude-sonnet-5-5', 'p', '1',"
            " 0, 0, ?, 0, 1, 1, 0, ?, ?)",
            (new_id(), owner, cost, run_id, at.isoformat(timespec="microseconds")),
        )


def ask(gateway: Gateway, run_id: str | None = None) -> Completion[Note]:
    return gateway.complete(
        purpose=PURPOSE,
        prompt=PROMPT,
        inputs=INPUTS,
        schema=Note,
        model_role=ModelRole.REASONING,
        surface=LlmSurface.FUND,
        run_id=run_id,
    )


@pytest.fixture
def spy(gateway: Gateway) -> Spy:
    assert isinstance(gateway.transport, ReplayTransport)
    s = Spy(gateway.transport)
    gateway.transport = s
    return s


def test_the_monthly_budget_spent_refuses_before_sending(
    gateway: Gateway, spy: Spy, user_db: UserDatabase, plant: Planter
) -> None:
    plant(GOOD, inputs=INPUTS)
    spend(user_db, 60.0)
    spend(user_db, 40.0)
    result = ask(gateway)
    assert result.plain_reason is PlainReason.MONTHLY_BUDGET
    assert spy.sent == []  # nothing reached the model
    assert result.grounding is None and result.cost_usd == 0
    assert "$100.00 spent of $100.00" in result.messages[0]


def test_last_months_spend_does_not_count(
    gateway: Gateway, spy: Spy, user_db: UserDatabase, plant: Planter
) -> None:
    plant(GOOD, inputs=INPUTS)
    spend(user_db, 100.0, at=datetime(2026, 11, 30, 23, 59, 59, tzinfo=UTC))
    assert ask(gateway).ok and len(spy.sent) == 1


def test_warns_at_eighty_percent_and_still_answers(
    gateway: Gateway, user_db: UserDatabase, plant: Planter
) -> None:
    plant(GOOD, inputs=INPUTS)
    spend(user_db, 80.0)
    result = ask(gateway)
    assert result.ok and result.budget_warning


def test_no_warning_below_eighty_percent(gateway: Gateway, plant: Planter) -> None:
    plant(GOOD, inputs=INPUTS)
    assert not ask(gateway).budget_warning


def test_run_budget_refuses(
    gateway: Gateway, spy: Spy, user_db: UserDatabase, plant: Planter
) -> None:
    plant(GOOD, inputs=INPUTS)
    spend(user_db, 0.999, run_id="run-1")
    assert ask(gateway, run_id="run-1").plain_reason is PlainReason.RUN_BUDGET
    assert spy.sent == []
    assert ask(gateway, run_id="run-2").ok  # another run has its own dollar


def test_the_retry_is_checked_too(
    tmp_path: Path, cfg: GatewayConfig, recordings: Path, user_db: UserDatabase, plant: Planter
) -> None:
    """The first attempt's cost counts against the cap before the retry is sent."""
    bad = '{"note": "no conviction"}'
    plant(bad, inputs=INPUTS, usage=Usage(1_000, 100_000))  # $1.002 at Sonnet prices
    tight = replace(cfg, run_budget_usd=1.0)
    spy = Spy(ReplayTransport(recordings))
    result = ask(Gateway(tight, spy, user_db, clock=lambda: NOW))
    assert result.plain_reason is PlainReason.RUN_BUDGET and len(spy.sent) == 1
    assert result.grounding is not None and result.grounding.attempts == 1
    assert result.cost_usd == pytest.approx(1.002)


def test_unpriced_model_is_not_sent(
    cfg: GatewayConfig, recordings: Path, user_db: UserDatabase
) -> None:
    other = replace(cfg, models={**cfg.models, ModelRole.REASONING: "claude-unpriced-9"})
    spy = Spy(ReplayTransport(recordings))
    result = ask(Gateway(other, spy, user_db, clock=lambda: NOW))
    assert result.plain_reason is PlainReason.UNPRICED and spy.sent == []


def test_env_overrides_the_monthly_cap(tmp_path: Path) -> None:
    settings = make_settings(llm_monthly_budget_usd=5.0, llm_run_budget_usd=0.25)
    cfg = GatewayConfig.resolve(settings)
    assert (cfg.monthly_budget_usd, cfg.run_budget_usd) == (5.0, 0.25)
    assert GatewayConfig.resolve(make_settings()).monthly_budget_usd == 100.0


# --- pricing ------------------------------------------------------------------------------------


def request(chars: int, max_tokens: int = 1_000) -> Request:
    return build_request(
        model="claude-sonnet-5-5",
        prompt=PROMPT,
        inputs={"x": "a" * chars},
        context=None,
        schema=Note,
        max_tokens=max_tokens,
    )


def test_estimate_is_an_upper_bound_from_characters_and_max_tokens() -> None:
    r = request(10_000, max_tokens=2_000)
    tokens = estimate_input_tokens(r)
    assert tokens >= 5_000  # ≥ chars / 2
    est = estimate_cost(SONNET, r)
    # Input at the cache-write rate ($2.50 > $2.00 input), output at max_tokens.
    assert est == pytest.approx((tokens * 2.50 + 2_000 * 10.00) / 1e6)


def test_haiku_above_its_price_tier_cannot_be_estimated() -> None:
    assert estimate_cost(HAIKU, request(1_000)) is not None
    assert estimate_cost(HAIKU, request(250_000)) is None  # ~125k tokens > 100k


def test_actual_cost_prices_every_token_kind() -> None:
    u = Usage(
        input_tokens=10_000, output_tokens=2_000, cache_read_tokens=40_000, cache_write_tokens=5_000
    )
    # 10k×$2 + 2k×$10 + 40k×$0.10 + 5k×$2.50, per million.
    assert actual_cost(SONNET, u) == pytest.approx(0.02 + 0.02 + 0.004 + 0.0125)


def test_check_budget_verdicts() -> None:
    r = request(100)

    def verdict(price: ModelPrice | None, month: float, run: float) -> BudgetCheck:
        return check_budget(
            price=price,
            request=r,
            month_usd=month,
            run_usd=run,
            monthly_cap=50.0,
            run_cap=1.0,
            warn_fraction=0.8,
        )

    assert verdict(SONNET, 0, 0).verdict is Verdict.OK
    assert verdict(SONNET, 50, 0).verdict is Verdict.MONTHLY
    assert verdict(SONNET, 0, 1).verdict is Verdict.RUN
    assert verdict(None, 0, 0).verdict is Verdict.UNPRICED
    assert verdict(SONNET, 40, 0).warn


def test_month_starts_at_utc_midnight_on_the_first() -> None:
    assert month_start(NOW) == datetime(2026, 12, 1, tzinfo=UTC)
