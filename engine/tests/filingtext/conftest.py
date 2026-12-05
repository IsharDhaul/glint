"""Real trimmed filings (`glint fixtures sec-text`), unpacked and extracted once per session."""

from dataclasses import dataclass
from pathlib import Path

import orjson
import pytest

from glint.filingtext.config import load_config
from glint.filingtext.fetch import FetchedFiling
from glint.filingtext.models import FilingText
from glint.filingtext.service import document_text, extract_folder
from glint.fixtures.sec_text import FIXTURE_DIR, materialize

FIXTURES = ("AAPL-10-K", "AAPL-10-Q", "TSM-20-F", "ASML-20-F", "NTR-40-F")


@dataclass(frozen=True)
class Extracted:
    name: str
    folder: Path
    company: str
    result: FilingText

    def text(self, document: str) -> str:
        return document_text(self.folder, document)


@pytest.fixture(scope="session")
def extracted(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Extracted]:
    raw = tmp_path_factory.mktemp("raw")
    out: dict[str, Extracted] = {}
    for name in FIXTURES:
        fixture = FIXTURE_DIR / name
        folder = materialize(fixture, raw)
        company = orjson.loads((fixture / "fixture.json").read_bytes())["name"]
        result = extract_folder(FetchedFiling.from_folder(folder), load_config(), company)
        out[name] = Extracted(name, folder, company, result)
    return out
