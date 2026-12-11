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
from glint.contracts.enums import AgentRole, LlmMode
from glint.core.paths import Paths
from glint.fund import cli as fund_cli
from glint.fund.prices import PriceBook
from glint.llm.client import Gateway
from glint.llm.config import GatewayConfig
from glint.research.suite import write_suite_build
from glint.user.db import UserDatabase
from tests.agents.conftest import (
    ScriptedTransport,
    analyst_answer,
    no_action_answer,
    pm_answer,
    risk_answer,
)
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


def test_cli_shows_a_no_action_and_the_ledger_row(
    db_dir: Path, cli_room: ScriptedTransport, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The demo (WT-64): a debate that ends with no action, and its NO_ACTION ledger row."""
    monkeypatch.setattr(fund_cli, "console", Console(width=250))
    assert runner.invoke(app, ["fund", "init"]).exit_code == 0
    assert runner.invoke(app, ["research", TICKER, "--no-llm"]).exit_code == 0
    with duckdb.connect(str(db_dir / "builds" / f"{BUILD}.duckdb"), read_only=True) as con:
        cik = con.execute("SELECT cik FROM companies WHERE primary_ticker = ?", [TICKER]).fetchone()
    assert cik is not None
    c = claim_for(UserDatabase(Paths.from_settings().user_db), str(cik[0]))

    # Forced by code: the model proposed, with a probability below the threshold.
    cli_room.say(AgentRole.ANALYST, analyst_answer(TICKER, c, size=0.08, p_thesis=0.5))
    forced = runner.invoke(app, ["fund", "run", "--ticker", TICKER])
    assert forced.exit_code == 0, forced.output
    out = forced.output
    assert "· no_action ·" in out and "buy to 8.0%" in out  # the model's answer is still shown
    assert "p_thesis 50.0% (the agent's estimate, not a fact)" in out
    assert "upside 30.0% · downside −20.0% (the agent's choices)" in out
    assert (
        "kill criterion: stop_loss:-0.15 (code evaluates it if the decision keeps this trigger)"
        in out
    )
    assert "kill criterion: Free cash flow turns negative. (the next review reads it)" in out
    assert "key unknown: Does the margin hold through a weaker year?" in out
    assert (
        "no action · LOW_PROBABILITY · forced by code: the first proposal's p_thesis below"
        " abstain.min_p_thesis" in out
    )
    assert "applies to the first proposal" not in out  # a first proposal is compared
    assert "below the fund's threshold (55.0%" in out
    assert "limit check" not in out.replace("no limit check", "")

    # The analyst's own answer.
    cli_room.say_no_action(no_action_answer(TICKER, [c], reason="STALE_DATA"))
    own = runner.invoke(app, ["fund", "run", "--ticker", TICKER])
    assert own.exit_code == 0, own.output
    assert "no action (STALE_DATA)" in own.output
    assert "no action · STALE_DATA · the analyst's answer" in own.output
    assert "why: The figures a thesis would rest on are missing from the digest." in own.output

    refused = runner.invoke(
        app, ["fund", "run", "--approve", out.split("Debate ", 1)[1].split()[0]]
    )
    assert refused.exit_code == 1 and "no_action" in refused.output

    led = runner.invoke(app, ["fund", "ledger", "--tail", "5"])
    assert led.exit_code == 0, led.output
    rows = [line for line in led.output.splitlines() if "no_action" in line]
    assert len(rows) == 2
    assert "LOW_PROBABILITY · by code (p_thesis below the threshold)" in rows[0]
    assert "p_thesis 50.0% (its estimate)" in rows[0] and "1 turn" in rows[0]
    assert "STALE_DATA · by the analyst" in rows[1]
    assert "hash chain: verified" in led.output


def test_cli_run_without_saved_screens_says_so(db_dir: Path, cli_room: ScriptedTransport) -> None:
    assert runner.invoke(app, ["fund", "init"]).exit_code == 0
    result = runner.invoke(app, ["fund", "run"])
    assert result.exit_code == 0, result.output
    assert "0 debate(s)" in result.output and "save a screen first" in result.output


def test_cli_shows_a_revision_s_p_thesis_with_the_threshold_it_was_not_checked_against(
    db_dir: Path, cli_room: ScriptedTransport
) -> None:
    """Decided 2026-12-11: the threshold applies to the first proposal only. A revision below it
    goes on to the PM, and the CLI says the threshold wasn't compared with it, never a pass."""
    assert runner.invoke(app, ["fund", "init"]).exit_code == 0
    assert runner.invoke(app, ["research", TICKER, "--no-llm"]).exit_code == 0
    with duckdb.connect(str(db_dir / "builds" / f"{BUILD}.duckdb"), read_only=True) as con:
        cik = con.execute("SELECT cik FROM companies WHERE primary_ticker = ?", [TICKER]).fetchone()
    assert cik is not None
    c = claim_for(UserDatabase(Paths.from_settings().user_db), str(cik[0]))
    cli_room.say(AgentRole.ANALYST, analyst_answer(TICKER, c, size=0.08, p_thesis=0.55))
    cli_room.say(AgentRole.RISK, risk_answer(0.04))
    cli_room.say(AgentRole.ANALYST, analyst_answer(TICKER, c, size=0.04, p_thesis=0.52))
    cli_room.say(AgentRole.PM, pm_answer("approve", 0.04))
    result = runner.invoke(app, ["fund", "run", "--ticker", TICKER])
    assert result.exit_code == 0, result.output
    out = result.output
    assert "awaiting your decision" in out
    lines = [x.strip() for x in out.splitlines() if x.strip().startswith("p_thesis")]
    assert lines[0].startswith("p_thesis 55.0% (the agent's estimate, not a fact) · upside")
    assert lines[1].startswith(
        "p_thesis revised to 52.0% (the agent's estimate, not a fact); the threshold applies to"
        " the first proposal · upside"
    )
    assert len(lines) == 2
