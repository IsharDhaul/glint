# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false
"""`GET /api/prices/{ticker}` (WT-20) on the small synthetic build."""

from pathlib import Path

import duckdb
from fastapi.testclient import TestClient

from glint.contracts.metrics import MetricRegistry
from glint.contracts.prices import PricesResponse
from tests.api.conftest import ClientFor, write_test_build


def test_bars_splits_as_of_and_build_id(client: TestClient, small_data_dir: Path) -> None:
    r = client.get("/api/prices/syn0097")
    assert r.status_code == 200, r.text
    body = PricesResponse.model_validate(r.json())
    assert body.build_id == "syn-small" and r.headers["X-Glint-Build-Id"] == "syn-small"
    assert body.ticker == "SYN0097" and body.adjusted is False
    assert body.as_of is not None and body.as_of.isoformat() == "2026-01-01"
    assert len(body.bars) == 253 and body.bars[-1].date == body.as_of
    assert [b.date for b in body.bars] == sorted(b.date for b in body.bars)
    assert [(s.split_from, s.split_to) for s in body.splits] == [(1.0, 2.0)]
    with duckdb.connect(str(small_data_dir / "builds" / "syn-small.duckdb"), read_only=True) as con:
        rows = con.execute(
            "SELECT date, open, high, low, close, volume, vwap FROM prices_daily"
            " WHERE ticker = 'SYN0097' ORDER BY date"
        ).fetchall()
    assert [tuple(b.model_dump().values()) for b in body.bars] == rows


def test_window_is_inclusive_and_splits_are_not_windowed(client: TestClient) -> None:
    full = client.get("/api/prices/SYN0097").json()
    split_day = full["splits"][0]["execution_date"]
    dates = [b["date"] for b in full["bars"]]
    after = dates[dates.index(split_day) + 1]
    r = client.get(f"/api/prices/SYN0097?from={after}&to={dates[-2]}").json()
    assert [b["date"] for b in r["bars"]] == dates[dates.index(after) : -1]
    assert r["splits"] == full["splits"], "every split, so bars can be put on one basis"
    assert client.get(f"/api/prices/SYN0097?from={dates[-1]}").json()["bars"] == full["bars"][-1:]


def test_last_close_is_the_price_metric(client: TestClient) -> None:
    for t in ("SYN0001", "SYN0002", "SYN0003"):
        price = client.get(f"/api/companies/{t}").json()["metrics"]["price"]["value"]
        bars = client.get(f"/api/prices/{t}").json()["bars"]
        if price is not None:
            assert bars[-1]["close"] == price


def test_benchmark_resolves_without_being_a_company(client: TestClient) -> None:
    r = client.get("/api/prices/spy?from=2025-12-01")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["ticker"] == "SPY" and body["bars"] and body["splits"] == []
    assert all(b["date"] >= "2025-12-01" for b in body["bars"])
    assert all(h["ticker"] != "SPY" for h in client.get("/api/search?q=SPY").json()["results"])


def test_unknown_ticker_404_and_bad_window_422(client: TestClient) -> None:
    r = client.get("/api/prices/NOPE")
    assert r.status_code == 404
    assert r.json()["error"] == "UNKNOWN_TICKER" and r.json()["build_id"] == "syn-small"
    r = client.get("/api/prices/SYN0001?from=2025-12-02&to=2025-12-01")
    assert r.status_code == 422 and r.json()["error"] == "INVALID_REQUEST"
    assert client.get("/api/prices/SYN0001?from=yesterday").status_code == 422


def test_window_with_no_sessions_is_empty_not_filled(client: TestClient) -> None:
    body = client.get("/api/prices/SYN0001?from=2026-06-01").json()
    assert body["bars"] == [] and body["as_of"] == "2026-01-01"


def test_share_classes_punctuation_and_a_company_without_bars(
    tmp_path: Path, live_registry: MetricRegistry, client_for: ClientFor
) -> None:
    """SYN0003 gains a second class, `BRK.B`, with bars of its own (twice SYN0003's closes);
    SYN0002 has no bars at all."""
    data = tmp_path / "data"
    db = write_test_build(data, "syn-classes", live_registry, n=10)
    with duckdb.connect(str(db)) as con:
        con.execute(
            "UPDATE companies SET tickers = ['SYN0003', 'BRK.B'] WHERE primary_ticker = 'SYN0003'"
        )
        con.execute(
            "INSERT INTO prices_daily SELECT 'BRK.B', date, open * 2, high * 2, low * 2, close * 2,"
            " volume, vwap * 2 FROM prices_daily WHERE ticker = 'SYN0003'"
        )
        con.execute("DELETE FROM prices_daily WHERE ticker = 'SYN0002'")
    client = client_for(data)
    primary = client.get("/api/prices/SYN0003").json()
    for asked in ("BRKB", "brk.b", "BRK.B"):
        other = client.get(f"/api/prices/{asked}").json()
        assert other["ticker"] == "BRK.B", asked
        assert [b["close"] for b in other["bars"]] == [2 * b["close"] for b in primary["bars"]]
    r = client.get("/api/prices/SYN0002")
    assert r.status_code == 200
    assert r.json()["bars"] == [] and r.json()["as_of"] == "2026-01-01"  # missing, not filled
