"""`web/mocks/fund_next_reviews.json` is the engine's answer for the illustrative fund, one row per
holding, and regenerates byte for byte."""

from pathlib import Path

import orjson

from glint.agents import review_mock
from glint.core.paths import Paths
from glint.fixtures import synthetic
from glint.fund import mock as fund_mock


def test_the_next_review_mock_is_the_engine_s_answer(db_dir: Path, tmp_path: Path) -> None:
    mocks = tmp_path / "mocks"
    db_path, build = synthetic.run(60, 7, Paths.from_settings(), mocks)
    first = (mocks / review_mock.MOCK_FILE).read_bytes()
    tickers = [c.ticker for c in build.companies[: synthetic.MOCK_PRICE_TICKERS]]
    user_db = fund_mock.export_mocks(db_path, tickers, tmp_path / "again", work=tmp_path / "w")
    again = review_mock.export_mock(db_path, user_db, tmp_path / "again")
    assert again.read_bytes() == first

    body = orjson.loads(first)
    held = [
        p["ticker"] for p in orjson.loads((mocks / "fund_positions.json").read_bytes())["positions"]
    ]
    assert sorted(r["ticker"] for r in body["reviews"]) == sorted(held)
    # The scenario's orders weren't decided by a debate: no date, and the reason says so.
    for r in body["reviews"]:
        assert r["status"] == "unavailable" and r["due_from"] is None
        assert r["note"]["code"] == "no_decision"
