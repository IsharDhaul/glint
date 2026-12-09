"""`GET /api/fund/scorecard` and `glint fund scorecard` on a synthetic build (WT-63 step 6)."""

# Starlette's TestClient is untyped without the optional httpx2 package.
# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false
# pyright: reportUnknownArgumentType=false
import hashlib
import json
from pathlib import Path

import duckdb
import pytest
from fastapi.testclient import TestClient
from typer.testing import CliRunner

from glint.api.app import create_app
from glint.api.build import BuildManager
from glint.cli import app as cli
from glint.contracts.fund import ScorecardResponse
from glint.contracts.metrics import load_registry
from glint.contracts.screen import Screen
from glint.core.paths import Paths
from glint.fund import engine, store
from glint.fund.prices import PriceBook
from glint.scorecard import cli as scorecard_cli
from glint.user.db import UserDatabase
from glint.user.repos import SavedScreens, ScreenRuns
from glint.user.runs import evaluate
from tests.api.conftest import write_test_build

SCREEN = {
    "filters": {"op": "and", "children": [{"metric": "roic", "cmp": "gte", "value": 0.05}]},
    "rank": {"method": "percentile_composite", "factors": [{"metric": "roic", "weight": 1.0}]},
}


@pytest.fixture
def data(db_dir: Path) -> Path:
    write_test_build(db_dir, "syn-card", load_registry(treat_all_as_live=True), n=60)
    return db_dir


def _client(data: Path, tmp_path: Path) -> tuple[TestClient, UserDatabase]:
    db = UserDatabase(data / "user.sqlite")
    manager = BuildManager(Paths(raw_dir=tmp_path / "raw", db_dir=data))
    return TestClient(create_app(manager, user_db=db)), db


def _fund_with_a_real_run(data: Path, db: UserDatabase, sessions: int) -> None:
    """A fund started `sessions` sessions back, and one saved screen run recorded today by the
    saved-screens code itself (so the run carries the rank order as the app stores it)."""
    build = duckdb.connect(str(data / "builds" / "syn-card.duckdb"), read_only=True)
    prices = PriceBook.from_build(build, "syn-card")
    owner = db.ensure().id
    con = db.connect()
    f = store.start(con, owner, inception=prices.calendar[-sessions], capital=1_000_000)
    engine.advance(con, owner, f.id, prices, prices.latest)
    row = SavedScreens(con, owner).create("Quality", SCREEN)
    ev = evaluate(
        build, Screen.model_validate(SCREEN), load_registry(treat_all_as_live=True), "syn-card"
    )
    stored = ScreenRuns(con, owner).record(row.id, ev)
    assert stored.ranked_json is not None and stored.ranked_json["ranked"] is True
    con.close()
    build.close()


def test_route_is_404_without_a_fund_then_serves_the_contract(data: Path, tmp_path: Path) -> None:
    c, db = _client(data, tmp_path)
    assert c.get("/api/fund/scorecard").status_code == 404
    _fund_with_a_real_run(data, db, sessions=6)
    before = hashlib.sha256((data / "user.sqlite").read_bytes()).hexdigest()
    r = c.get("/api/fund/scorecard")
    assert r.status_code == 200, r.text
    body = ScorecardResponse.model_validate(r.json())
    assert body.build_id == "syn-card"
    card = body.scorecard
    assert [b.id.value for b in card.books] == [
        "fund",
        "spy",
        "equal_weight_screen",
        "screen_rules",
    ]
    assert card.sessions == 6 and card.settings.top_n == 10
    # The run was stored today (wall clock), after the synthetic build's last session: no session
    # may use it, so both screen books are empty and say why. Nothing is back-filled.
    for b in card.books[2:]:
        assert b.runs == [] and b.total_return.value is None and b.total_return.note is not None
        assert "dated after the latest session" in b.total_return.note.message
    notices = {n.code.value for n in card.notices}
    assert {"shadow_books", "too_early", "no_risk_ratios", "no_screen_run"} <= notices
    assert "conviction_not_probability" in notices
    assert hashlib.sha256((data / "user.sqlite").read_bytes()).hexdigest() == before


runner = CliRunner()


def test_cli_prints_books_and_notices_and_json(
    data: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(scorecard_cli.console, "width", 220)
    r = runner.invoke(cli, ["fund", "scorecard"], terminal_width=220)
    assert r.exit_code == 1 and "No fund yet" in r.output
    _, db = _client(data, tmp_path)
    _fund_with_a_real_run(data, db, sessions=6)
    r = runner.invoke(cli, ["fund", "scorecard"], terminal_width=220)
    assert r.exit_code == 0, r.output
    for text in ("Equal-weight screen (shadow book)", "Screen-only rules (shadow book)", "SPY",
                 "not a backtest", "too_early: Too early to tell", "Conviction is not a probability",
                 "price return only"):  # fmt: skip
        assert text in r.output, text
    r = runner.invoke(cli, ["fund", "scorecard", "--json"])
    assert r.exit_code == 0, r.output
    card = json.loads(r.output)
    assert card["price_return_only"] is True and len(card["books"]) == 4
    assert card["notices"][0]["code"] == "shadow_books"


def test_cli_prints_a_screen_name_with_brackets_as_text(
    data: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A user's screen name is text: Rich must not read "[quality]" as markup (dropping it) or
    fail on "[/v1]". The run is back-dated so a book follows it and prints its name."""
    monkeypatch.setattr(scorecard_cli.console, "width", 240)
    _, db = _client(data, tmp_path)
    _fund_with_a_real_run(data, db, sessions=6)
    con = db.connect()
    con.execute("UPDATE saved_screens SET name = 'Growth [quality] screen [/v1]'")
    con.execute("UPDATE screen_runs SET run_at = '2025-01-01T00:00:00+00:00'")
    con.close()
    r = runner.invoke(cli, ["fund", "scorecard"], terminal_width=240)
    assert r.exit_code == 0, r.output
    assert "followed Growth [quality] screen [/v1] run of 2025-01-01" in r.output
    assert "Fund holds:" not in r.output  # no position yet: nothing to list
