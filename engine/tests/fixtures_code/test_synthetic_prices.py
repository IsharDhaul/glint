# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false
"""WT-20: synthetic bars agree with the synthetic metrics, and the mocks serve the build's bars."""

from datetime import date
from pathlib import Path

import orjson
import polars as pl
import pytest
from fastapi.testclient import TestClient

from glint.api.app import create_app
from glint.contracts.metrics import load_registry
from glint.core.paths import Paths
from glint.fixtures import synthetic
from glint.fixtures.synthetic_prices import SESSIONS, SeriesSpec, build_frames, sessions

END = date(2026, 1, 1)


@pytest.fixture(scope="module")
def build() -> synthetic.SyntheticBuild:
    return synthetic.generate(400, 7, load_registry(treat_all_as_live=True))


def test_sessions_are_weekdays_ending_at_as_of() -> None:
    days = sessions(END)
    assert len(days) == SESSIONS and days[-1] == END and days == sorted(days)
    assert all(d.weekday() < 5 for d in days)


def test_deterministic_and_each_series_depends_only_on_its_own_spec() -> None:
    a = SeriesSpec("SYN0001", 1, 27.5, 0.1, 0.3, 1e6)
    b = SeriesSpec("SYN0097", 97, None, None, None, None)
    both, _ = build_frames([a, b], END)
    again, _ = build_frames([a, b], END)
    alone, _ = build_frames([b], END)
    assert both.equals(again)
    assert both.filter(pl.col("ticker") == "SYN0097").equals(alone)


def test_bars_agree_with_the_company_s_metrics(build: synthetic.SyntheticBuild) -> None:
    bars, splits = synthetic.price_frames(build)
    assert bars.select("ticker", "date").is_duplicated().sum() == 0
    assert bars["close"].null_count() == 0 and (bars["close"] > 0).all()
    shape = bars.select(
        (pl.col("low") <= pl.min_horizontal("open", "close")).all().alias("low"),
        (pl.col("high") >= pl.max_horizontal("open", "close")).all().alias("high"),
    )
    assert shape.row(0) == (True, True)
    split_tickers = set(splits["ticker"])
    checked = 0
    for c, v in zip(build.companies, build.values, strict=True):
        closes = bars.filter(pl.col("ticker") == c.ticker)["close"]
        assert closes.len() == SESSIONS
        price, ret = v.get("price"), v.get("return_12m")
        if price is not None:
            assert closes[-1] == price, c.ticker
        if isinstance(price, float) and isinstance(ret, float) and c.ticker not in split_tickers:
            # Only the first close is rounded (to cents), so the year's return is within that.
            assert closes[-1] / closes[0] - 1 == pytest.approx(ret, abs=0.01 * (1 + ret)), c.ticker
            checked += 1
    assert checked > 300


def test_split_bars_are_unadjusted(build: synthetic.SyntheticBuild) -> None:
    bars, splits = synthetic.price_frames(build)
    assert splits.rows()[:2] == [
        ("SYN0097", sessions(END)[SESSIONS // 2], 1.0, 2.0),
        ("SYN0194", sessions(END)[SESSIONS // 2], 10.0, 1.0),
    ]
    for ticker, day, split_from, split_to in splits.rows():
        s = bars.filter(pl.col("ticker") == ticker)
        before = s.filter(pl.col("date") < day)["close"][-1]
        on = s.filter(pl.col("date") == day)["close"][0]
        # A 2-for-1 halves the quoted price overnight (plus one day's move).
        assert on / before == pytest.approx(split_from / split_to, rel=0.25), ticker
    spy = bars.filter(pl.col("ticker") == "SPY")
    assert spy.height == SESSIONS and spy["close"][-1] == 480.0


def test_mock_prices_are_the_api_s_answers(db_dir: Path, tmp_path: Path) -> None:
    mocks = tmp_path / "mocks"
    synthetic.run(60, 7, Paths.from_settings(), mocks)
    doc = orjson.loads((mocks / "prices.json").read_bytes())
    assert doc["synthetic"] is True
    tickers = sorted(doc["tickers"])
    # the first MOCK_PRICE_TICKERS, the coherent pair and SPY
    assert len(tickers) == synthetic.MOCK_PRICE_TICKERS + 3 and "SPY" in tickers
    client = TestClient(create_app())
    for ticker in ("SYN0001", "SYN0025", "SYNQ", "SYNW", "SPY"):
        assert client.get(f"/api/prices/{ticker}").json() == doc["tickers"][ticker], ticker
    assert "SYN0026" not in doc["tickers"]
