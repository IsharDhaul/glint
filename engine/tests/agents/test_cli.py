"""`glint fund run` (WT-33 step 6) on the suite's synthetic build, with planted answers. Never
real data."""

import logging
from collections.abc import Iterator
from pathlib import Path

import duckdb
import pytest
from rich.console import Console
from typer.testing import CliRunner

from glint.agents import cli as agents_cli
from glint.cli import app
from glint.contracts.enums import LlmMode
from glint.core.paths import Paths
from glint.fund.prices import PriceBook
from glint.llm.client import Gateway
from glint.llm.config import GatewayConfig
from glint.research.suite import write_suite_build
from glint.user.db import UserDatabase
from tests.agents.conftest import ScriptedTransport
from tests.agents.test_api import BUILD, TICKER, claim_for, plant
from tests.api.conftest import point_at
from tests.conftest import make_settings

runner = CliRunner()


@pytest.fixture(autouse=True)
def restore_glint_logging() -> Iterator[None]:
    """`glint research` calls configure_logging(), which stops "glint" records propagating; put
    the logger back so later tests' caplog still sees them."""
    logger = logging.getLogger("glint")
    saved = (list(logger.handlers), logger.propagate, logger.level)
    yield
    logger.handlers[:], logger.propagate, logger.level = saved[0], saved[1], saved[2]


@pytest.fixture
def cli_room(db_dir: Path, monkeypatch: pytest.MonkeyPatch) -> ScriptedTransport:
    write_suite_build(db_dir / "builds" / f"{BUILD}.duckdb")
    point_at(db_dir, BUILD)
    monkeypatch.setattr(agents_cli, "console", Console(width=250))
    transport = ScriptedTransport()
    settings = make_settings(
        db_dir=db_dir, raw_dir=db_dir.parent / "raw", llm_cache_dir=db_dir.parent / "llm-cache",
        llm_mode=LlmMode.REPLAY.value,
    )  # fmt: skip
    cfg = GatewayConfig.resolve(settings)

    def gateway(_settings: object, user_db: UserDatabase) -> Gateway:
        return Gateway(cfg, transport, user_db)

    monkeypatch.setattr(agents_cli, "open_gateway", gateway)
    return transport


def test_cli_debate_show_and_approve(db_dir: Path, cli_room: ScriptedTransport) -> None:
    assert runner.invoke(app, ["fund", "init"]).exit_code == 0
    assert runner.invoke(app, ["research", TICKER, "--no-llm"]).exit_code == 0
    with duckdb.connect(str(db_dir / "builds" / f"{BUILD}.duckdb"), read_only=True) as con:
        cik = con.execute("SELECT cik FROM companies WHERE primary_ticker = ?", [TICKER]).fetchone()
        assert PriceBook.from_build(con, BUILD).calendar
    assert cik is not None
    plant(cli_room, claim_for(UserDatabase(Paths.from_settings().user_db), str(cik[0])))

    result = runner.invoke(app, ["fund", "run", "--ticker", TICKER])
    assert result.exit_code == 0, result.output
    out = result.output
    assert "awaiting_decision" in out and "limit check (proposal" in out
    assert "the agent's choice" in out and "grounded" in out
    debate_id = out.split("Debate ", 1)[1].split(" ")[0]

    shown = runner.invoke(app, ["fund", "run", "--show", debate_id])
    assert shown.exit_code == 0 and debate_id in shown.output

    too_big = runner.invoke(app, ["fund", "run", "--approve", debate_id, "--size", "50"])
    assert too_big.exit_code == 1 and "checked size" in too_big.output
    ok = runner.invoke(app, ["fund", "run", "--approve", debate_id, "--reason", "fine"])
    assert ok.exit_code == 0, ok.output
    assert "decision · approve" in ok.output and "next session's close" in ok.output


def test_cli_run_without_saved_screens_says_so(db_dir: Path, cli_room: ScriptedTransport) -> None:
    assert runner.invoke(app, ["fund", "init"]).exit_code == 0
    result = runner.invoke(app, ["fund", "run"])
    assert result.exit_code == 0, result.output
    assert "0 debate(s)" in result.output and "save a screen first" in result.output
