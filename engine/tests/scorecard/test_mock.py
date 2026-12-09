"""The scorecard mock is the API's answer for the illustrative fund, and regenerates byte for
byte (WT-63 step 6)."""

# Starlette's TestClient is untyped without the optional httpx2 package.
# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false
from pathlib import Path

import orjson
from fastapi.testclient import TestClient

from glint.api.app import create_app
from glint.contracts.fund import ScorecardResponse
from glint.core.paths import Paths
from glint.core.settings import REPO_ROOT
from glint.fixtures import synthetic
from glint.fund import mock as fund_mock
from glint.scorecard import mock
from glint.user.db import UserDatabase


def test_mock_scorecard_is_the_api_s_answer_and_deterministic(db_dir: Path, tmp_path: Path) -> None:
    mocks = tmp_path / "mocks"
    db_path, build = synthetic.run(60, 7, Paths.from_settings(), mocks)
    first = (mocks / mock.MOCK_FILE).read_bytes()
    tickers = [c.ticker for c in build.companies[: synthetic.MOCK_PRICE_TICKERS]]
    user_db = fund_mock.export_mocks(db_path, tickers, tmp_path / "again", work=tmp_path / "w")
    assert mock.export_mock(db_path, user_db, tickers, tmp_path / "again").read_bytes() == first

    client = TestClient(create_app(user_db=UserDatabase(user_db)))
    assert client.get("/api/fund/scorecard").json() == orjson.loads(first)

    card = ScorecardResponse.model_validate_json(first).scorecard
    assert card.sessions == fund_mock.MOCK_SESSIONS
    fund, spy, equal_weight, rules = card.books
    assert all(b.total_return.value is not None for b in card.books)
    assert all(b.sharpe.value is not None for b in card.books)  # 119 returns ≥ min_sessions
    assert {u.screen_name for u in equal_weight.runs} == {mock.SCREEN_NAME}
    assert "Illustrative" in mock.SCREEN_NAME and "synthetic" in mock.SCREEN_NAME
    assert all(u.ranked for u in rules.runs) and 0 < len(rules.holdings) <= card.settings.top_n
    assert fund.shadow is False and spy.holdings == []
    p = card.process
    assert {k for k, n in p.debates.items() if n} == {
        "approved", "resized", "rejected", "blocked", "withheld",
    }  # fmt: skip
    assert card.matured_decisions == card.calibration.matured > 0
    assert card.calibration.label == "Conviction is not a probability"


def test_the_committed_mock_matches_the_contract() -> None:
    body = (REPO_ROOT / "web" / "mocks" / mock.MOCK_FILE).read_bytes()
    card = ScorecardResponse.model_validate_json(body).scorecard
    assert len(card.books) == 4 and card.notices[0].code.value == "shadow_books"
