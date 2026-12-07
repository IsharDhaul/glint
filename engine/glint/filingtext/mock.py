"""A real annual report for mock mode (WT-45): `web/mocks/filing_text.json`.

`glint fixtures synthetic` calls `export_mocks`. Synthetic companies have no filings, so the
sample is a real one: the trimmed Apple 10-K committed for the filing-text tests
(`tests/fixtures/sec-text/AAPL-10-K`, text unchanged from EDGAR). The file maps `AAPL` to the body
of `GET /api/filings/AAPL/text`, made by the same extraction the API runs. It is a real filing of
a real company and the page labels it so; it is never attached to a synthetic company
(principle 13). No network: the fixture is unpacked into a temporary folder.
"""

import tempfile
from pathlib import Path

import orjson

from glint.contracts.filing import FilingTextResponse
from glint.filingtext.config import load_config
from glint.filingtext.fetch import FetchedFiling
from glint.filingtext.service import extract_folder
from glint.fixtures.sec_text import FIXTURE_DIR, materialize

MOCK_FILE = "filing_text.json"
FIXTURE = "AAPL-10-K"


def response(build_id: str) -> tuple[str, FilingTextResponse]:
    fixture = FIXTURE_DIR / FIXTURE
    about = orjson.loads((fixture / "fixture.json").read_bytes())
    with tempfile.TemporaryDirectory(prefix="glint-filing-mock-") as tmp:
        folder = materialize(fixture, Path(tmp))
        filing = extract_folder(FetchedFiling.from_folder(folder), load_config(), about["name"])
    ticker = str(about["ticker"])
    return ticker, FilingTextResponse(
        build_id=build_id, ticker=ticker, filing=filing, null_reason=None, message=None
    )


def export_mocks(out: Path, build_id: str) -> None:
    ticker, body = response(build_id)
    out.mkdir(parents=True, exist_ok=True)
    (out / MOCK_FILE).write_bytes(
        orjson.dumps(
            {ticker: body.model_dump(mode="json")},
            option=orjson.OPT_INDENT_2 | orjson.OPT_SORT_KEYS,
        )
        + b"\n"
    )
