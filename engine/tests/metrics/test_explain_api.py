# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false
"""`GET /api/companies/{ticker}/metrics/{metric}/explain` on a build written from the fixtures:
the same recomputation as `glint metrics --explain`, as contract fields."""

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import duckdb
import pytest
from fastapi.testclient import TestClient

from glint.api.app import create_app
from glint.api.build import BuildManager
from glint.contracts.db import DB_SCHEMA_VERSION, CurrentPointer
from glint.core.paths import Paths
from glint.user.db import UserDatabase

URL = "/api/companies/{t}/metrics/{m}/explain"


@pytest.fixture
def client(build: Path, db_dir: Path, tmp_path: Path) -> TestClient:
    pointer = CurrentPointer(
        build_id="fixture",
        path=f"builds/{build.name}",
        db_schema_version=DB_SCHEMA_VERSION,
        synthetic=False,
        created_at=datetime(2026, 10, 29, tzinfo=UTC),
    )
    (db_dir / "current.json").write_text(pointer.model_dump_json())
    manager = BuildManager(Paths(raw_dir=db_dir.parent / "raw", db_dir=db_dir))
    return TestClient(create_app(manager, user_db=UserDatabase(tmp_path / "u" / "user.sqlite")))


def _get(client: TestClient, ticker: str, metric: str) -> dict[str, Any]:
    r = client.get(URL.format(t=ticker, m=metric))
    assert r.status_code == 200, r.text
    return r.json()


def test_filing_inputs_carry_tag_period_and_accession(client: TestClient) -> None:
    body = _get(client, "AAPL", "operating_margin")
    assert body["inputs_note"] is None and body["value"] is not None
    by_label = {i["label"]: i for i in body["inputs"]}
    rev = by_label["revenue_ttm"]
    assert rev["source"] == "filing" and rev["line_item"] == "revenue"
    assert rev["basis"] == "ttm" and rev["period_end"] and rev["unit"] == "USD"
    assert rev["accession"] and rev["value"] > 0
    # Every filing input names a tag unless it was summed or derived (then the latest accession).
    for i in body["inputs"]:
        if i["source"] == "filing":
            assert i["accession"], i
            assert i["tag"] or i["derived"] or i["basis"] == "ttm", i


def test_shares_come_from_the_filings(client: TestClient) -> None:
    body = _get(client, "AAPL", "eps_growth_yoy")
    tags = {i["tag"] for i in body["inputs"] if i["line_item"] == "diluted_shares"}
    assert "WeightedAverageNumberOfDilutedSharesOutstanding" in tags


def test_price_input_names_the_close(client: TestClient) -> None:
    body = _get(client, "AAPL", "market_cap")
    prices = [i for i in body["inputs"] if i["source"] == "price"]
    assert prices and prices[0]["ticker"] == "AAPL" and prices[0]["period_end"] == "2026-10-28"


def test_stored_value_mismatch_withholds_inputs(build: Path, client: TestClient) -> None:
    # The build opens on the first request: change the stored value before it.
    with duckdb.connect(str(build)) as con:
        con.execute(
            "UPDATE metrics_snapshot SET operating_margin = operating_margin + 1"
            " WHERE ticker = 'AAPL'"
        )
    body = _get(client, "AAPL", "operating_margin")
    assert body["inputs"] is None and body["inputs_note"]["code"] == "STALE_DATA"


def test_missing_raw_files(db_dir: Path, client: TestClient) -> None:
    (db_dir.parent / "raw" / "sec" / "2026-10-29" / "companies.parquet").unlink()
    body = _get(client, "AAPL", "operating_margin")
    assert body["inputs"] is None and body["inputs_note"]["code"] == "MISSING_INPUT"


def test_unknown_metric_and_ticker(client: TestClient) -> None:
    assert client.get(URL.format(t="AAPL", m="nope")).json()["error"] == "UNKNOWN_METRIC"
    assert (
        client.get(URL.format(t="ZZZZ", m="operating_margin")).json()["error"] == "UNKNOWN_TICKER"
    )
