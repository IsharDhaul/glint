# Starlette's TestClient is untyped without the optional httpx2 package.
# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false
"""`/api/valuation/…` and `glint valuation` (WT-25 step 5) on a synthetic build with filing rows."""

import sqlite3
from datetime import timedelta
from pathlib import Path

import duckdb
import pytest
from fastapi.testclient import TestClient
from rich.console import Console
from typer.testing import CliRunner

from glint.api.app import create_app
from glint.api.build import BuildManager
from glint.cli import app
from glint.contracts.config import load_valuation
from glint.contracts.enums import AssumptionSetter, NoteCode
from glint.contracts.metrics import load_registry
from glint.contracts.valuation import CompsResponse, DcfConfigResponse, DcfResponse
from glint.core.paths import Paths
from glint.fixtures import dcf_mock
from glint.user.db import UserDatabase
from glint.valuation import cli as valuation_cli
from tests.api.conftest import write_test_build
from tests.valuation.conftest import fin_row, priced_company

runner = CliRunner()


@pytest.fixture(autouse=True)
def _wide_console(monkeypatch: pytest.MonkeyPatch) -> None:
    """Rich wraps at 80 columns under CliRunner; tests read whole words."""
    monkeypatch.setattr(valuation_cli, "console", Console(width=250))


DEMO = {"assumptions": {"growth": 0.08, "discount_rate": 0.09, "terminal_growth": 0.03}}


@pytest.fixture
def data_dir(tmp_path: Path) -> tuple[Path, str]:
    """A synthetic build with FCF and diluted shares filed for one priced company."""

    data = tmp_path / "data"
    db = write_test_build(data, "syn-val", load_registry(treat_all_as_live=True), n=120)
    with duckdb.connect(str(db)) as con:
        cik, ticker, mrq, _ = priced_company(con)
        # A net debt the DCF's value comfortably covers, so a value per share comes out.
        con.execute("UPDATE metrics_snapshot SET net_debt = 1e8 WHERE cik = ?", [cik])
        fin_row(con, cik, "fcf", "ttm", mrq, value=5.0e8, accn="0000000001-26-000020")
        fin_row(con, cik, "diluted_shares", "q", mrq, value=1.0e8, start=mrq - timedelta(days=90),
                accn="0000000001-26-000020", unit="shares")  # fmt: skip
    return data, ticker


@pytest.fixture
def client(data_dir: tuple[Path, str], tmp_path: Path) -> TestClient:
    """As tests.api's `client_for`: a temp user.sqlite, never the real one (principle 9)."""
    manager = BuildManager(Paths(raw_dir=tmp_path / "raw", db_dir=data_dir[0]))
    return TestClient(create_app(manager, user_db=UserDatabase(tmp_path / "user" / "user.sqlite")))


def _stored(tmp_path: Path) -> list[sqlite3.Row]:
    path = tmp_path / "user" / "user.sqlite"
    if not path.exists():  # nothing has opened the user database: nothing was stored
        return []
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    try:
        return con.execute("SELECT * FROM valuations ORDER BY created_at").fetchall()
    except sqlite3.OperationalError:  # opened but no table yet
        return []
    finally:
        con.close()


def test_dcf_computes_lists_inputs_and_is_stored_with_set_by(
    client: TestClient, data_dir: tuple[Path, str], tmp_path: Path
) -> None:
    _, ticker = data_dir
    r = client.post(f"/api/valuation/{ticker.lower()}/dcf", json={**DEMO, "set_by": "agent"})
    assert r.status_code == 200, r.text
    body = DcfResponse.model_validate(r.json())
    assert body.build_id == "syn-val" and body.ticker == ticker
    assert body.set_by is AssumptionSetter.AGENT and body.assumptions.years == 10
    assert body.result.value_per_share is not None and body.result.implied_growth is not None
    assert [i.name for i in body.inputs] == ["fcf_ttm", "net_debt", "diluted_shares", "price"]
    assert all(i.source for i in body.inputs)
    rows = _stored(tmp_path)
    assert len(rows) == 1
    assert (rows[0]["ticker"], rows[0]["kind"], rows[0]["set_by"], rows[0]["build_id"]) == (
        ticker, "dcf", "agent", "syn-val",
    )  # fmt: skip
    assert '"growth":0.08' in rows[0]["assumptions_json"]
    assert rows[0]["owner_id"]


def test_the_mock_config_is_what_the_route_answers(client: TestClient) -> None:
    """Mock mode's `valuation_config.json` is built by the same rule as the route (WT-53)."""
    mock = dcf_mock.config_response(load_valuation().dcf, "syn-val").model_dump(mode="json")
    assert client.get("/api/valuation/config").json() == mock


def test_default_dcf_is_a_read_that_stores_nothing_and_matches_the_post(
    client: TestClient, data_dir: tuple[Path, str], tmp_path: Path
) -> None:
    """A page can show the default case on load: GET answers what POST would on the configured
    defaults (set_by default), and writes no row."""
    _, ticker = data_dir
    got = client.get(f"/api/valuation/{ticker}/dcf")
    assert got.status_code == 200, got.text
    body = DcfResponse.model_validate(got.json())
    assert body.set_by is AssumptionSetter.DEFAULT and body.result.value_per_share is not None
    assert body.assumptions.years == 10
    assert _stored(tmp_path) == []
    cfg = client.get("/api/valuation/config").json()
    posted = client.post(
        f"/api/valuation/{ticker}/dcf",
        json={
            "assumptions": {
                "growth": cfg["growth"]["default"],
                "discount_rate": cfg["discount_rate"]["default"],
                "terminal_growth": cfg["terminal_growth"]["default"],
                "years": cfg["years"]["default"],
            },
            "set_by": "default",
        },
    )
    assert posted.json() == got.json()
    assert len(_stored(tmp_path)) == 1  # only the POST wrote


def test_default_dcf_without_inputs_says_why_and_unknown_tickers_404(client: TestClient) -> None:
    other = client.get("/api/search?q=SYN0090").json()["results"][0]["ticker"]
    r = client.get(f"/api/valuation/{other}/dcf")
    assert r.status_code == 200, r.text
    res = r.json()["result"]
    assert res["value_per_share"] is None and res["note"]["code"]
    assert client.get("/api/valuation/NOPE/dcf").status_code == 404


def test_dcf_outside_the_ranges_is_422_in_words(
    client: TestClient, data_dir: tuple[Path, str], tmp_path: Path
) -> None:
    _, ticker = data_dir
    bad = {"assumptions": {"growth": 0.5, "discount_rate": 0.09, "terminal_growth": 0.08}}
    r = client.post(f"/api/valuation/{ticker}/dcf", json=bad)
    assert r.status_code == 422, r.text
    body = r.json()
    assert body["error"] == "INVALID_REQUEST" and body["path"] == ["body", "assumptions"]
    assert "Growth 50% is outside the allowed range" in body["message"]
    assert "Terminal growth 8%" in body["message"]
    assert _stored(tmp_path) == []


def test_dcf_config_serves_the_yaml_and_the_server_accepts_its_edges(
    client: TestClient, data_dir: tuple[Path, str]
) -> None:
    """The page limits its sliders to this: every bound is config's, and every bound is accepted."""
    r = client.get("/api/valuation/config")
    assert r.status_code == 200, r.text
    got = DcfConfigResponse.model_validate(r.json())
    cfg = load_valuation().dcf
    assert got.build_id == "syn-val"
    assert (got.growth.min, got.growth.default, got.growth.max) == (
        cfg.growth.min, cfg.growth.default, cfg.growth.max,
    )  # fmt: skip
    assert (got.discount_rate.min, got.discount_rate.max) == (
        cfg.discount_rate.min, cfg.discount_rate.max,
    )  # fmt: skip
    assert (got.terminal_growth.min, got.terminal_growth.max) == (
        cfg.terminal_growth.min, cfg.terminal_growth.max,
    )  # fmt: skip
    assert (got.years.min, got.years.default, got.years.max) == (1, 10, cfg.explicit_years)
    assert got.min_discount_minus_terminal == cfg.min_discount_minus_terminal
    _, ticker = data_dir
    edges = {  # the corners a slider can reach: all inside what POST accepts
        "assumptions": {"growth": got.growth.max, "discount_rate": got.discount_rate.max,
                        "terminal_growth": got.terminal_growth.min, "years": got.years.min},
    }  # fmt: skip
    assert client.post(f"/api/valuation/{ticker}/dcf", json=edges).status_code == 200
    low = {"assumptions": {"growth": got.growth.min, "discount_rate": got.discount_rate.min,
                           "terminal_growth": got.terminal_growth.min, "years": got.years.max}}  # fmt: skip
    assert client.post(f"/api/valuation/{ticker}/dcf", json=low).status_code == 200


def test_dcf_without_filing_inputs_is_null_with_a_reason(client: TestClient) -> None:
    other = client.get("/api/search?q=SYN0090").json()["results"][0]["ticker"]
    r = client.post(f"/api/valuation/{other}/dcf", json=DEMO)
    assert r.status_code == 200, r.text
    res = r.json()["result"]
    assert res["value_per_share"] is None and res["note"]["code"] in {
        NoteCode.MISSING_INPUT, NoteCode.NOT_APPLICABLE_SECTOR, NoteCode.FOREIGN_PRICE_BASIS,
    }  # fmt: skip


def test_comps_answer_and_unknown_tickers_404(
    client: TestClient, data_dir: tuple[Path, str]
) -> None:
    _, ticker = data_dir
    r = client.get(f"/api/valuation/{ticker}/comps")
    assert r.status_code == 200, r.text
    body = CompsResponse.model_validate(r.json())
    assert body.build_id == "syn-val" and body.ticker == ticker and body.peer_rule
    assert [m.metric_id for m in body.metrics] == [
        "pe_ttm",
        "ev_ebit",
        "ev_sales",
        "p_fcf",
        "fcf_yield",
    ]
    for path, method in (("/api/valuation/NOPE/comps", "GET"), ("/api/valuation/NOPE/dcf", "POST")):
        r = client.request(method, path, json=DEMO)
        assert r.status_code == 404 and r.json()["error"] == "UNKNOWN_TICKER"


def test_cli_demo_prints_inputs_dcf_and_comps(data_dir: tuple[Path, str]) -> None:
    data, ticker = data_dir
    db = data / "builds" / "syn-val.duckdb"
    r = runner.invoke(app, ["valuation", ticker, "--dcf", "growth=8", "discount=9", "terminal=3",
                            "--db", str(db)], terminal_width=200)  # fmt: skip
    assert r.exit_code == 0, r.output
    for text in ("fcf_ttm", "net_debt", "diluted_shares", "0000000001-26-000020", "set by person",
                 "growth 8.00% a year for 10 years", "Value per share: $", "price implies",
                 "Peers:", "comps"):  # fmt: skip
        assert text in r.output, text
    assert "investment advice" not in r.output


def test_cli_defaults_and_refusals(data_dir: tuple[Path, str]) -> None:
    data, ticker = data_dir
    db = str(data / "builds" / "syn-val.duckdb")
    r = runner.invoke(app, ["valuation", ticker, "--no-comps", "--db", db], terminal_width=200)
    assert r.exit_code == 0 and "set by default" in r.output and "growth 5.00%" in r.output
    r = runner.invoke(app, ["valuation", ticker, "--dcf", "growth=40", "--db", db])
    assert r.exit_code == 2 and "Growth 40% is outside the allowed range" in r.output
    r = runner.invoke(app, ["valuation", ticker, "--dcf", "speed=4", "--db", db])
    assert r.exit_code == 2
    r = runner.invoke(app, ["valuation", ticker, "growth=8", "--db", db])
    assert r.exit_code == 2, "assumptions need --dcf"
    r = runner.invoke(app, ["valuation", "NOPE", "--db", db])
    assert r.exit_code == 1 and "not in this build" in r.output


def test_nan_assumptions_are_422_and_nothing_is_stored(
    client: TestClient, data_dir: tuple[Path, str], tmp_path: Path
) -> None:
    _, ticker = data_dir
    body = '{"assumptions": {"growth": NaN, "discount_rate": 0.09, "terminal_growth": 0.03}}'
    r = client.post(f"/api/valuation/{ticker}/dcf", content=body,
                    headers={"content-type": "application/json"})  # fmt: skip
    assert r.status_code == 422, r.text
    assert _stored(tmp_path) == []
    r = runner.invoke(app, ["valuation", ticker, "--dcf", "growth=nan", "--no-comps", "--db",
                            str(data_dir[0] / "builds" / "syn-val.duckdb")])  # fmt: skip
    assert r.exit_code == 2 and "finite number" in r.output
