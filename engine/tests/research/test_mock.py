"""Mock-mode research reports are the API's answers and regenerate byte for byte (WT-29)."""

from pathlib import Path

import orjson

from glint.contracts.enums import ReportMode
from glint.contracts.research import ResearchResponse
from glint.research.mock import MOCK_FILE, export_mocks


def test_mocks_are_plain_api_answers_and_deterministic(synthetic_db: Path, tmp_path: Path) -> None:
    tickers = ["SYN0001", "SYN0002", "NOPE"]
    export_mocks(synthetic_db, tickers, tmp_path / "a")
    export_mocks(synthetic_db, tickers, tmp_path / "b")
    a = (tmp_path / "a" / MOCK_FILE).read_bytes()
    assert a == (tmp_path / "b" / MOCK_FILE).read_bytes()
    bodies = orjson.loads(a)
    assert sorted(bodies) == ["SYN0001", "SYN0002"]
    for ticker, body in bodies.items():
        r = ResearchResponse.model_validate(body).report
        assert r is not None and r.ticker == ticker
        assert r.mode is ReportMode.PLAIN and r.plain_reason and r.claims
