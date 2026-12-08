"""`/api/fund…` and `glint fund …` on a synthetic build (WT-26 step 8)."""

# Starlette's TestClient is untyped without the optional httpx2 package.
# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false
# pyright: reportUnknownArgumentType=false
from pathlib import Path

import duckdb
import pytest
from fastapi.testclient import TestClient
from typer.testing import CliRunner

from glint.api.app import create_app
from glint.api.build import BuildManager
from glint.cli import app as cli
from glint.contracts.enums import OrderSide
from glint.contracts.fund import OrderRequest
from glint.contracts.metrics import load_registry
from glint.core.paths import Paths
from glint.fund import cli as fund_cli
from glint.fund import engine, store
from glint.fund.broker import PaperBroker
from glint.fund.clock import ReplayClock
from glint.fund.prices import PriceBook
from glint.user.db import UserDatabase
from tests.api.conftest import write_test_build


@pytest.fixture
def data(db_dir: Path) -> Path:
    write_test_build(db_dir, "syn-fund", load_registry(treat_all_as_live=True), n=60)
    return db_dir


def _client(data: Path, tmp_path: Path) -> tuple[TestClient, UserDatabase]:
    db = UserDatabase(data / "user.sqlite")
    manager = BuildManager(Paths(raw_dir=tmp_path / "raw", db_dir=data))
    return TestClient(create_app(manager, user_db=db)), db


def _prices(data: Path) -> PriceBook:
    con = duckdb.connect(str(data / "builds" / "syn-fund.duckdb"), read_only=True)
    return PriceBook.from_build(con, "syn-fund")


def test_api_before_and_after_init(data: Path, tmp_path: Path) -> None:
    c, _ = _client(data, tmp_path)
    r = c.get("/api/fund")
    assert r.status_code == 200 and r.json()["fund"] is None and r.json()["summary"] is None
    for path in ("/api/fund/positions", "/api/fund/nav", "/api/fund/ledger"):
        assert c.get(path).status_code == 404, path

    r = c.post("/api/fund/init", json={"name": "Test paper fund", "starting_capital": 250_000})
    assert r.status_code == 200, r.text
    body = r.json()
    last = _prices(data).latest.isoformat()
    assert body["fund"]["inception"] == last and body["fund"]["mode"] == "human"
    assert body["fund"]["mandate_version"] == 1 and body["build_id"] == "syn-fund"
    assert body["summary"]["nav"] == 250_000 and body["summary"]["session"] == last
    assert body["summary"]["price_return_only"] is True
    # One session: no daily return yet, so volatility and beta are null and say why.
    summ = body["summary"]
    assert summ["cash_weight"] == 1.0 and summ["max_drawdown"] == 0.0
    assert summ["returns_used"] == 0
    assert summ["volatility"] is None and summ["beta"] is None
    assert summ["notes"]["volatility"]["code"] == "INSUFFICIENT_HISTORY"
    assert summ["notes"]["beta"]["code"] == "INSUFFICIENT_HISTORY"

    again = c.post("/api/fund/init", json={"name": "Second"})
    assert again.status_code == 422 and "one fund" in again.json()["message"]

    nav = c.get("/api/fund/nav").json()
    assert [p["session"] for p in nav["points"]] == [last]
    assert c.get("/api/fund/ledger?tail=0").status_code == 422
    led = c.get("/api/fund/ledger?tail=2").json()
    assert led["chain_verified"] is True
    assert [e["event_type"] for e in led["events"]] == ["mandate_version", "nav"]
    pos = c.get("/api/fund/positions").json()
    assert pos["positions"] == [] and pos["cash"] == 250_000


def test_api_positions_after_a_replayed_fill(data: Path, tmp_path: Path) -> None:
    c, db = _client(data, tmp_path)
    prices = _prices(data)
    con = db.connect()
    owner = db.ensure().id
    start = prices.calendar[-6]
    f = store.start(con, owner, inception=start, capital=100_000)
    engine.advance(con, owner, f.id, prices, start)
    row = (
        duckdb.connect(str(data / "builds" / "syn-fund.duckdb"), read_only=True)
        .execute("SELECT primary_ticker FROM companies WHERE primary_ticker IS NOT NULL LIMIT 1")
        .fetchone()
    )
    assert row is not None
    ticker = str(row[0])
    close = prices.close(ticker, start)
    assert close is not None
    qty = float(int(10_000 / close)) or 1.0
    ack = PaperBroker(con, owner, prices, ReplayClock(prices.calendar, start)).submit(
        OrderRequest(fund_id=f.id, ticker=ticker, side=OrderSide.BUY, quantity=qty)
    )
    assert ack.accepted, ack.reason
    engine.advance(con, owner, f.id, prices, prices.latest)

    pos = c.get("/api/fund/positions").json()
    (p,) = pos["positions"]
    assert p["ticker"] == ticker and p["quantity"] == qty
    assert p["close"] == prices.close(ticker, prices.latest)
    assert p["value"] == pytest.approx(qty * p["close"])
    nav = c.get("/api/fund/nav").json()["points"]
    assert len(nav) == 6
    assert nav[-1]["nav"] == pytest.approx(pos["cash"] + p["value"])
    assert p["weight"] == pytest.approx(p["value"] / nav[-1]["nav"])
    s = c.get("/api/fund").json()["summary"]
    assert s["return_since_inception"] == pytest.approx(nav[-1]["nav"] / 100_000 - 1)
    first_spy, last_spy = nav[0]["spy_close"], nav[-1]["spy_close"]
    assert s["spy_return_since_inception"] == pytest.approx(last_spy / first_spy - 1)
    assert s["cash_weight"] == pytest.approx(pos["cash"] / nav[-1]["nav"])
    assert s["max_drawdown"] == pytest.approx(min(p["drawdown"] for p in nav))
    assert s["returns_used"] == len(nav) - 1


runner = CliRunner()


def test_cli_init_replay_nav_ledger(data: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(fund_cli.console, "width", 200)
    r = runner.invoke(cli, ["fund", "nav"])
    assert r.exit_code == 1 and "No fund yet" in r.output
    r = runner.invoke(cli, ["fund", "init", "--capital", "1000000"], terminal_width=200)
    assert r.exit_code == 0, r.output
    assert "1,000,000.00 USD" in r.output and "paper only" in r.output
    r = runner.invoke(cli, ["fund", "init"], terminal_width=200)
    assert r.exit_code == 1 and "one fund" in r.output
    r = runner.invoke(cli, ["fund", "replay"], terminal_width=200)
    assert r.exit_code == 0, r.output
    assert "Nothing to process" in r.output and "all hold" in r.output and "verified" in r.output
    r = runner.invoke(cli, ["fund", "nav"], terminal_width=200)
    assert r.exit_code == 0 and "1,000,000.00" in r.output, r.output
    assert "needs at least 20" in r.output
    r = runner.invoke(cli, ["fund", "ledger", "--tail", "20"], terminal_width=200)
    assert r.exit_code == 0 and "fund_init" in r.output and "verified" in r.output


def test_cli_replay_scenario_never_touches_the_user_db(
    data: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(fund_cli.console, "width", 200)
    prices = _prices(data)
    scen = tmp_path / "s.yaml"
    start, after = prices.calendar[-5], prices.calendar[-4]
    scen.write_text(
        f"start: {start}\ncapital: 50000\norders:\n"
        f"  - {{after: {after}, ticker: SPY, side: buy, quantity: 10}}\n"
        f"  - {{after: {after}, ticker: NOPE, side: buy, quantity: 1}}\n"
    )
    out = tmp_path / "scenario.sqlite"
    r = runner.invoke(
        cli, ["fund", "replay", "--scenario", str(scen), "--out", str(out)], terminal_width=200
    )
    assert r.exit_code == 0, r.output
    assert "rejected" in r.output and "NOPE" in r.output and "all hold" in r.output
    assert out.exists() and not (data / "user.sqlite").exists()
