"""Shared fixtures for the calls tests: one generated corpus per session (it takes ~0.2 s)."""

import gzip
import json
from pathlib import Path

import pytest

from glint.calls import corpus as corpus_io
from glint.calls.corpus import Corpus
from glint.calls.generator import generate

FIXTURES = Path(__file__).parent.parent / "fixtures" / "calls"
SEED = 7


@pytest.fixture(scope="session")
def corpus() -> Corpus:
    return generate(SEED)


@pytest.fixture(scope="session")
def corpus_dir(tmp_path_factory: pytest.TempPathFactory, corpus: Corpus) -> Path:
    out = tmp_path_factory.mktemp("calls") / "fictional"
    corpus_io.write(corpus, out)
    return out


def sec_companies() -> list[tuple[str, list[str]]]:
    """SEC's company list (names and tickers), as of the fixture's `retrieved` date."""
    data = json.loads(gzip.decompress((FIXTURES / "sec_company_names.json.gz").read_bytes()))
    return [(name, [ticker] if ticker else []) for name, ticker in data["data"]]
