"""`glint llm usage --by purpose --by model` (WT-68 step 5): grouping, batch and cache savings."""

from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

import pytest
from typer.testing import CliRunner

from glint.cli import app
from glint.contracts.config import load_llm
from glint.contracts.enums import LlmSurface, ModelRole
from glint.contracts.user import LlmCallRow
from glint.llm.cli import group_lines, usd_text
from glint.llm.metering import record_call
from glint.llm.usage import GroupBy, UsageGroup, usage_groups
from glint.user.db import UserDatabase, new_id
from tests.llm.conftest import NOW

PRICES = load_llm().prices
runner = CliRunner()


def row(
    owner: str,
    purpose: str,
    model: str,
    cost: float,
    *,
    tokens: tuple[int, int, int, int] = (0, 0, 0, 0),  # input, read, write, write_1h
    hit: bool = False,
    batch: str | None = None,
    at: datetime = NOW,
    attempts: int | None = None,
) -> LlmCallRow:
    inp, read, write, write_1h = tokens
    return LlmCallRow(
        id=new_id(),
        owner_id=owner,
        purpose=purpose,
        surface=LlmSurface.FUND,
        model_role=ModelRole.REASONING,
        model=model,
        prompt_name=purpose,
        prompt_version="1",
        input_tokens=inp,
        output_tokens=0,
        cache_read_tokens=read,
        cache_write_tokens=write,
        cost_usd=cost,
        cache_hit=hit,
        grounded=True,
        attempts=(0 if hit else 1) if attempts is None else attempts,
        latency_ms=0,
        run_id=None,
        ref_kind=None,
        ref_id=None,
        created_at=at,
        cache_write_1h_tokens=write_1h,
        batch_id=batch,
    )


@pytest.fixture
def seeded(db_dir: Path) -> UserDatabase:
    db = UserDatabase(db_dir / "user.sqlite")
    owner = db.ensure().id
    with closing(db.connect()) as con:
        for r in (
            # analyst on Sonnet: one write of 20,000, then a read of 20,000
            row(owner, "agent_analyst", "claude-sonnet-5-5", 0.06, tokens=(800, 0, 20_000, 0)),
            row(owner, "agent_analyst", "claude-sonnet-5-5", 0.02, tokens=(800, 20_000, 0, 0)),
            # PM on Opus: a one-hour write of 10,000 tokens
            row(owner, "agent_pm", "claude-opus-5-5", 0.10, tokens=(5_000, 0, 10_000, 10_000)),
            # evidence labels on Haiku, batched: $0.01 paid at half price
            row(owner, "evidence_guidance", "claude-haiku-5-5", 0.01, batch="msgbatch_1"),
            # an answer-cache hit: free, no tokens
            row(owner, "agent_analyst", "claude-sonnet-5-5", 0.0, hit=True),
            # last month: not counted
            row(owner, "agent_pm", "claude-opus-5-5", 9.0, at=datetime(2026, 11, 30, tzinfo=UTC)),
        ):
            record_call(con, r)
    return db


def groups(db: UserDatabase, by: list[GroupBy], fraction: float | None = 0.5) -> list[UsageGroup]:
    with closing(db.connect()) as con:
        return usage_groups(con, db.ensure().id, NOW, by=by, prices=PRICES, batch_fraction=fraction)


def test_by_purpose_and_model_sums_the_month(seeded: UserDatabase) -> None:
    got = {g.key: g for g in groups(seeded, [GroupBy.PURPOSE, GroupBy.MODEL])}
    assert list(got) == [
        ("agent_pm", "claude-opus-5-5"),
        ("agent_analyst", "claude-sonnet-5-5"),
        ("evidence_guidance", "claude-haiku-5-5"),
    ]  # by spend
    a = got[("agent_analyst", "claude-sonnet-5-5")]
    assert (a.calls, a.answer_cache_hits, a.cost_usd) == (3, 1, pytest.approx(0.08))
    assert a.hit_rate == pytest.approx(20_000 / 41_600)
    assert got[("agent_pm", "claude-opus-5-5")].calls == 1  # November's row left out


def test_cache_saving_is_reads_saved_minus_the_write_premium(seeded: UserDatabase) -> None:
    got = {g.key: g for g in groups(seeded, [GroupBy.MODEL])}
    # Sonnet: 20,000 read at (2.00 − 0.10) saved, 20,000 written at (2.50 − 2.00) extra
    sonnet = (20_000 * 1.90 - 20_000 * 0.50) / 1e6
    assert got[("claude-sonnet-5-5",)].cache_saving_usd == pytest.approx(sonnet)
    # Opus: a one-hour write with no read yet is a cost, (8.00 − 4.00) a token
    assert got[("claude-opus-5-5",)].cache_saving_usd == pytest.approx(-10_000 * 4.0 / 1e6)


def test_batch_saving_is_list_price_minus_what_was_paid(seeded: UserDatabase) -> None:
    got = {g.key: g for g in groups(seeded, [GroupBy.PURPOSE])}
    labels = got[("evidence_guidance",)]
    assert (labels.batch_calls, labels.batch_saving_usd) == (1, pytest.approx(0.01))
    assert got[("agent_pm",)].batch_saving_usd == 0.0


def test_a_batched_call_that_also_went_live_claims_no_saving(db_dir: Path) -> None:
    """A grounding retry, or a result late or errored, adds a full-price live attempt to the
    batched row; metering doesn't split the two prices, so no saving is claimed for it."""
    db = UserDatabase(db_dir / "user.sqlite")
    owner = db.ensure().id
    with closing(db.connect()) as con:
        record_call(con, row(owner, "agent_review", "claude-sonnet-5-5", 0.01, batch="b1"))
        record_call(
            con,
            row(owner, "agent_review", "claude-sonnet-5-5", 0.03, tokens=(0, 5_000, 0, 0),
                batch="b1", attempts=2),
        )  # fmt: skip
    [g] = groups(db, [GroupBy.PURPOSE])
    assert g.batch_calls == 2 and g.cost_usd == pytest.approx(0.04)
    assert g.batch_saving_usd == pytest.approx(0.01)  # the batch-only call alone
    assert g.cache_saving_usd == 0.0  # the mixed row's reads aren't claimed


def test_no_saving_is_claimed_without_a_price(seeded: UserDatabase) -> None:
    got = {g.key: g for g in groups(seeded, [GroupBy.PURPOSE], fraction=None)}
    assert got[("evidence_guidance",)].batch_saving_usd is None
    with closing(seeded.connect()) as con:
        unpriced = usage_groups(
            con, seeded.ensure().id, NOW, by=[GroupBy.MODEL], prices={}, batch_fraction=0.5
        )
    assert {g.cache_saving_usd for g in unpriced if g.read_tokens} == {None}


def test_the_table_prints_dashes_for_unknown_savings(seeded: UserDatabase) -> None:
    lines = group_lines([GroupBy.PURPOSE], groups(seeded, [GroupBy.PURPOSE], fraction=None))
    assert lines[0].split()[:2] == ["purpose", "calls"]
    # a batched call can't be priced without the batch fraction, so neither total is claimed
    assert lines[-1].startswith("  saved this month at today's prices: prompt cache —, batch —")
    priced = group_lines([GroupBy.PURPOSE], groups(seeded, [GroupBy.PURPOSE]))
    assert "prompt cache −$0.0120" in priced[-1] and "batch $0.0100" in priced[-1]


@pytest.mark.usefixtures("seeded")
def test_the_command_groups_by_purpose_and_model() -> None:
    result = runner.invoke(app, ["llm", "usage", "--by", "purpose", "--by", "model"])
    assert result.exit_code == 0, result.output
    assert "agent_pm             claude-opus-5-5" in result.output
    assert "spend ladder: below every step" in result.output
    assert "saved this month at today's prices" in result.output
    plain = runner.invoke(app, ["llm", "usage"])
    assert "cache saved" not in plain.output and "agent_pm" in plain.output


def test_a_negative_saving_prints_with_the_sign_before_the_dollar() -> None:
    assert (usd_text(-0.00041), usd_text(-0.00001), usd_text(0.5), usd_text(None)) == (
        "−$0.0004",
        "$0.0000",
        "$0.5000",
        "—",
    )
