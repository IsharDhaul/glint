"""The mock fund history is the API's answer for a real replay, and regenerates byte for byte."""

# Starlette's TestClient is untyped without the optional httpx2 package.
# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false
from pathlib import Path

import orjson
from fastapi.testclient import TestClient

from glint.api.app import create_app
from glint.core.paths import Paths
from glint.fixtures import synthetic
from glint.fund import mock
from glint.user.db import UserDatabase


def test_mock_fund_is_the_api_s_answer_and_deterministic(db_dir: Path, tmp_path: Path) -> None:
    mocks = tmp_path / "mocks"
    db_path, build = synthetic.run(60, 7, Paths.from_settings(), mocks)
    first = {name: (mocks / name).read_bytes() for name in mock.MOCK_FILES}
    tickers = [c.ticker for c in build.companies[: synthetic.MOCK_PRICE_TICKERS]]
    user_db = mock.export_mocks(db_path, tickers, tmp_path / "again", work=tmp_path / "w")
    assert {n: (tmp_path / "again" / n).read_bytes() for n in mock.MOCK_FILES} == first

    client = TestClient(create_app(user_db=UserDatabase(user_db)))
    for name, url in zip(
        mock.MOCK_FILES,
        ("/api/fund", "/api/fund/positions", "/api/fund/nav", "/api/fund/ledger"),
        strict=True,
    ):
        assert client.get(url).json() == orjson.loads(first[name]), name

    fund = orjson.loads(first["fund.json"])
    assert "Illustrative" in fund["fund"]["name"]
    assert orjson.loads(first["fund_ledger.json"])["chain_verified"] is True
    assert len(orjson.loads(first["fund_nav.json"])["points"]) == mock.MOCK_SESSIONS
    assert len(orjson.loads(first["fund_positions.json"])["positions"]) >= 4
