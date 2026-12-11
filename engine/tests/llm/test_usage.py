"""Usage: month-to-date spend from `llm_calls`, by purpose, in the CLI and GET /api/usage."""

# Starlette's TestClient is untyped without the optional httpx2 package.
# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false
from collections.abc import Iterator
from contextlib import closing
from datetime import UTC, date, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from typer.testing import CliRunner

from glint.api.app import create_app
from glint.cli import app
from glint.contracts.enums import LlmSurface, ModelRole
from glint.contracts.user import LlmCallRow
from glint.llm.config import GatewayConfig
from glint.llm.metering import record_call
from glint.llm.usage import usage_summary
from glint.user.db import UserDatabase, new_id
from tests.llm.conftest import NOW

runner = CliRunner()


def call(
    owner: str, purpose: str, cost: float, *, at: datetime = NOW, hit: bool = False
) -> LlmCallRow:
    return LlmCallRow(
        id=new_id(),
        owner_id=owner,
        purpose=purpose,
        surface=LlmSurface.RESEARCH,
        model_role=ModelRole.REASONING,
        model="claude-sonnet-5-5",
        prompt_name=purpose,
        prompt_version="1",
        input_tokens=0,
        output_tokens=0,
        cache_read_tokens=0,
        cache_write_tokens=0,
        cost_usd=0.0 if hit else cost,
        cache_hit=hit,
        grounded=True,
        attempts=0 if hit else 1,
        latency_ms=0,
        run_id=None,
        ref_kind=None,
        ref_id=None,
        created_at=at,
    )


def seed(db: UserDatabase) -> None:
    owner = db.ensure().id
    with closing(db.connect()) as con:
        for row in (
            call(owner, "research_narrative", 0.13),
            call(owner, "research_narrative", 0.12),
            call(owner, "research_narrative", 0, hit=True),
            call(owner, "agent_turn", 0.15),
            call(owner, "agent_turn", 9.99, at=datetime(2026, 11, 30, 23, 0, tzinfo=UTC)),
            call("another-owner", "agent_turn", 5.00),
        ):
            if row.owner_id == "another-owner":
                con.execute(
                    "INSERT OR IGNORE INTO owners (id, name, is_local, settings_json, created_at)"
                    " VALUES ('another-owner', 'other', 0, '{}', ?)",
                    (NOW.isoformat(),),
                )
            record_call(con, row)


def test_summary_counts_this_month_for_this_owner(
    cfg: GatewayConfig, user_db: UserDatabase
) -> None:
    seed(user_db)
    with closing(user_db.connect()) as con:
        u = usage_summary(con, user_db.ensure().id, NOW, cfg)
    assert u.month == date(2026, 12, 1)
    assert u.spent_usd == pytest.approx(0.40)  # 0.13 + 0.12 + 0 + 0.15; November and others out
    assert (u.calls, u.cache_hits) == (4, 1)
    assert [(p.purpose, p.calls, round(p.cost_usd, 4)) for p in u.by_purpose] == [
        ("research_narrative", 3, 0.25),
        ("agent_turn", 1, 0.15),
    ]
    assert (u.monthly_budget_usd, u.run_budget_usd, u.warn_fraction) == (100.0, 1.0, 0.8)
    assert u.model_available  # replay mode reaches recordings
    assert u.build_id is None


@pytest.fixture
def api(db_dir: Path) -> Iterator[tuple[TestClient, UserDatabase]]:
    db = UserDatabase(db_dir / "user.sqlite")
    with TestClient(create_app(user_db=db)) as client:
        yield client, db


def test_get_usage(api: tuple[TestClient, UserDatabase], monkeypatch: pytest.MonkeyPatch) -> None:
    client, db = api
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    owner = db.ensure().id
    with closing(db.connect()) as con:
        record_call(con, call(owner, "research_narrative", 0.13, at=datetime.now(UTC)))
    r = client.get("/api/usage")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["spent_usd"] == pytest.approx(0.13) and body["calls"] == 1
    assert body["monthly_budget_usd"] == 100.0 and body["warn_fraction"] == 0.8
    assert body["by_purpose"] == [
        {"purpose": "research_narrative", "calls": 1, "cost_usd": pytest.approx(0.13)}
    ]
    assert body["build_id"] is None


def test_usage_route_is_in_openapi() -> None:
    assert "get" in create_app().openapi()["paths"]["/api/usage"]


def test_cli_usage(db_dir: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")
    monkeypatch.setenv("GLINT_LLM_MODE", "live")
    db = UserDatabase(db_dir / "user.sqlite")
    with closing(db.connect()) as con:
        record_call(con, call(db.ensure().id, "research_narrative", 0.1342, at=datetime.now(UTC)))
    result = runner.invoke(app, ["llm", "usage"])
    assert result.exit_code == 0, result.output
    assert "$0.1342 of $100.00 (0.1%)" in result.output
    assert "1 calls, 0 answered from Glint's answer cache" in result.output
    assert "research_narrative" in result.output
    assert "Model: off (no ANTHROPIC_API_KEY)" in result.output
