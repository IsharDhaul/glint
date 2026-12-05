"""Mock-mode valuation files are the API's answers and regenerate byte for byte (WT-25)."""

from pathlib import Path

import orjson

from glint.contracts.valuation import CompsResponse, DcfResponse
from glint.valuation.mock import MOCK_FILES, export_mocks


def test_mocks_are_api_answers_and_deterministic(synthetic_db: Path, tmp_path: Path) -> None:
    tickers = ["SYN0001", "SYN0002", "SYN0003", "NOPE"]
    export_mocks(synthetic_db, tickers, tmp_path / "a")
    export_mocks(synthetic_db, tickers, tmp_path / "b")
    for name in MOCK_FILES:
        assert (tmp_path / "a" / name).read_bytes() == (tmp_path / "b" / name).read_bytes()
    comps = orjson.loads((tmp_path / "a" / "valuation_comps.json").read_bytes())
    dcfs = orjson.loads((tmp_path / "a" / "valuation_dcf.json").read_bytes())
    assert sorted(comps) == sorted(dcfs) == ["SYN0001", "SYN0002", "SYN0003"]
    for t in comps:
        CompsResponse.model_validate(comps[t])
        d = DcfResponse.model_validate(dcfs[t])
        assert d.set_by.value == "default"
        assert d.result.value_per_share is None and d.result.note is not None, "no filing rows"
