"""`glint fund review` from the terminal (WT-66 step 6), on the suite's synthetic build with
planted answers: the dry run, a hold and its ledger row, and a trade code turned into a hold.
Never real data."""

import logging
from collections.abc import Iterator
from contextlib import closing
from pathlib import Path

import duckdb
import pytest
from rich.console import Console
from typer.testing import CliRunner

from glint.agents import cli as agents_cli
from glint.agents.debate import Room, decide, start_and_run
from glint.cli import app
from glint.contracts.enums import AgentRole, DecisionOutcome, LedgerEventType, LlmMode
from glint.contracts.room import ProposalRequest
from glint.core.paths import Paths
from glint.fund import cli as fund_cli
from glint.fund import engine
from glint.fund.clock import ReplayClock
from glint.fund.prices import PriceBook
from glint.llm.client import Gateway
from glint.llm.config import GatewayConfig
from glint.research.suite import write_suite_build
from glint.user.db import UserDatabase
from tests.agents.conftest import (
    ScriptedTransport,
    analyst_answer,
    hold_answer,
    open_fund_at,
    pm_answer,
    risk_answer,
    say_review,
    trade_answer,
)
from tests.agents.test_api import BUILD, TICKER, claim_for
from tests.api.conftest import point_at
from tests.conftest import make_settings

runner = CliRunner()


@pytest.fixture(autouse=True)
def restore_glint_logging() -> Iterator[None]:
    """`glint research` calls configure_logging(), which stops "glint" records propagating; put
    the logger back so later tests' caplog still sees them (as `test_cli.py` does)."""
    logger = logging.getLogger("glint")
    saved = (list(logger.handlers), logger.propagate, logger.level)
    yield
    logger.handlers[:], logger.propagate, logger.level = saved[0], saved[1], saved[2]


@pytest.fixture
def scripted(
    db_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> tuple[ScriptedTransport, GatewayConfig]:
    """The suite build as the current build, and a gateway that plays planted answers."""
    write_suite_build(db_dir / "builds" / f"{BUILD}.duckdb")
    point_at(db_dir, BUILD)
    monkeypatch.setattr(agents_cli, "console", Console(width=250))
    monkeypatch.setattr(fund_cli, "console", Console(width=250))
    transport = ScriptedTransport()
    settings = make_settings(
        db_dir=db_dir, raw_dir=db_dir.parent / "raw", llm_cache_dir=db_dir.parent / "llm-cache",
        llm_mode=LlmMode.REPLAY.value,
    )  # fmt: skip
    cfg = GatewayConfig.resolve(settings)

    def gateway(_settings: object, user_db: UserDatabase) -> Gateway:
        return Gateway(cfg, transport, user_db)

    monkeypatch.setattr(agents_cli, "open_gateway", gateway)
    return transport, cfg


def cli_holding(db_dir: Path, transport: ScriptedTransport, cfg: GatewayConfig) -> str:
    """A fund in the CLI's own database that holds the suite company, decided 12 sessions before
    the build's last and processed to it (the CLI's clock is the build's last session)."""
    assert runner.invoke(app, ["research", TICKER, "--no-llm"]).exit_code == 0
    user_db = UserDatabase(Paths.from_settings().user_db)
    with duckdb.connect(str(db_dir / "builds" / f"{BUILD}.duckdb"), read_only=True) as con:
        prices = PriceBook.from_build(con, BUILD)
        cik = con.execute("SELECT cik FROM companies WHERE primary_ticker = ?", [TICKER]).fetchone()
        assert cik is not None
        session = prices.calendar[-12]
        fund_id = open_fund_at(user_db, prices, session)
        room = Room(
            user_db=user_db,
            prices=prices,
            gateway=Gateway(cfg, transport, user_db),
            clock=ReplayClock(prices.calendar, session),
            tickers=lambda t: t == TICKER,
        )
        key = claim_for(user_db, str(cik[0]))
        transport.say(AgentRole.ANALYST, analyst_answer(TICKER, key, size=0.06))
        transport.say(AgentRole.RISK, risk_answer(0.06))
        transport.say(AgentRole.PM, pm_answer("approve", 0.06))
        rec = start_and_run(room, ProposalRequest(ticker=TICKER))
        decide(room, rec.proposal.id, DecisionOutcome.APPROVE)
        with closing(user_db.connect()) as db:
            engine.advance(db, user_db.ensure().id, fund_id, prices, prices.latest)
    transport.sent.clear()
    return key


def test_cli_dry_run_then_a_hold_and_its_ledger_row(
    db_dir: Path, scripted: tuple[ScriptedTransport, GatewayConfig]
) -> None:
    cli_room, cfg = scripted
    cli_holding(db_dir, cli_room, cfg)

    dry = runner.invoke(app, ["fund", "review", "--dry-run"])
    assert dry.exit_code == 0, dry.output
    out = dry.output
    assert "dry run: no model call, nothing written" in out
    assert "Due: 1 (would run, in this order)" in out and "at most 5 a session" in out
    assert f"{TICKER} ·" in out and "the decision that last traded it" in out
    assert "• scheduled: Not reviewed since " in out
    assert "note: filings couldn't be read:" in out  # no SEC download in the test's raw folder
    assert cli_room.sent == []

    say_review(cli_room, "hold", hold_answer(TICKER))
    live = runner.invoke(app, ["fund", "review"])
    assert live.exit_code == 0, live.output
    out = live.output
    assert "Due: 1 (ran, in this order)" in out and "model cost $" in out
    assert "Review " in out and f"· {TICKER} · no_action ·" in out
    assert "due (scheduled): Not reviewed since " in out
    assert "hold (NO_NEW_EVIDENCE)" in out
    assert "kill criterion K2: cannot tell" in out
    assert "hold · NO_NEW_EVIDENCE · the analyst's answer · no limit check, no order" in out
    assert len(cli_room.sent) == 1

    led = runner.invoke(app, ["fund", "ledger", "--tail", "3"])
    assert led.exit_code == 0, led.output
    [row] = [line for line in led.output.splitlines() if " review " in line]
    assert f"{TICKER} · hold (NO_NEW_EVIDENCE) · p_thesis 60.0% (its estimate)" in row
    assert "0 new filings shown" in row
    assert "hash chain: verified" in led.output

    # The same session again: nothing is due, and no model is asked.
    again = runner.invoke(app, ["fund", "review"])
    assert again.exit_code == 0 and "Due: 0" in again.output
    assert "already reviewed this session" in again.output and len(cli_room.sent) == 1


def test_cli_trade_shows_a_forced_hold_as_code_s(
    db_dir: Path, scripted: tuple[ScriptedTransport, GatewayConfig]
) -> None:
    cli_room, cfg = scripted
    key = cli_holding(db_dir, cli_room, cfg)
    user_db = UserDatabase(Paths.from_settings().user_db)
    say_review(cli_room, "trade", trade_answer(TICKER, key, "sell", 0.0))
    live = runner.invoke(app, ["fund", "review"])
    assert live.exit_code == 0, live.output
    out = live.output
    assert "sell to 0.0%" in out  # the model's answer is still shown
    assert "hold (NO_NEW_EVIDENCE)" in out and "Code turned this sell into a hold" in out
    assert "forced by code: the trade cited nothing newer than the last look" in out
    led = runner.invoke(app, ["fund", "ledger", "--tail", "2"])
    [row] = [line for line in led.output.splitlines() if " review " in line]
    assert "hold (NO_NEW_EVIDENCE, by code: the analyst answered sell)" in row
    assert not [e for e in _events(user_db) if e is LedgerEventType.NO_ACTION]


def _events(user_db: UserDatabase) -> list[LedgerEventType]:
    with closing(user_db.connect()) as con:
        rows = con.execute("SELECT event_type FROM ledger_events ORDER BY seq").fetchall()
    return [LedgerEventType(r[0]) for r in rows]
