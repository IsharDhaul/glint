"""The model view: what the model reads holds only figures that resolve to claims (step 3).

Grounding lets an answer use any figure in its inputs. So if every figure in the model view
resolves to a claim (or a provenance date, quote or name), every grounded answer does too.
"""

from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path

import orjson
import pytest

from glint.filingtext.config import load_config
from glint.filingtext.fetch import FetchedFiling
from glint.filingtext.service import extract_folder
from glint.fixtures.sec_text import FIXTURE_DIR, materialize
from glint.llm.grounding import walk
from glint.llm.prompts import read_prompt_file
from glint.research.claims import unresolved
from glint.research.digest import Digest, build_digest
from glint.research.narrative import PROMPT_PATH, SECTIONS, model_view, numberless
from glint.research.suite import suite_digest, suite_inputs, write_suite_build


@pytest.fixture(scope="module")
def suite(tmp_path_factory: pytest.TempPathFactory) -> Iterator[tuple[Path, str]]:
    path = tmp_path_factory.mktemp("suite") / "suite.duckdb"
    yield path, write_suite_build(path)


def _leaves(view: dict[str, object]) -> list[tuple[str, object]]:
    return [(f.path, f.value) for f in walk(view)]


def _assert_view_resolves(d: Digest) -> None:
    for path, value in _leaves(model_view(d)):
        assert not isinstance(value, float | int) or isinstance(value, bool), (
            f"{path}: raw numbers never reach the model ({value!r})"
        )
        if isinstance(value, str):
            assert unresolved(value, d) == [], (path, value)


def test_suite_view_holds_only_claim_figures(suite: tuple[Path, str]) -> None:
    _assert_view_resolves(suite_digest(*suite))


def test_view_with_real_filing_quotes_holds_only_claim_figures(
    suite: tuple[Path, str], tmp_path_factory: pytest.TempPathFactory
) -> None:
    fixture = FIXTURE_DIR / "AAPL-10-K"
    folder = materialize(fixture, tmp_path_factory.mktemp("raw"))
    name = orjson.loads((fixture / "fixture.json").read_bytes())["name"]
    ft = extract_folder(FetchedFiling.from_folder(folder), load_config(), name)
    with_filing = build_digest(replace(suite_inputs(*suite), filing=ft, filing_null_reason=None))
    assert with_filing.filing is not None and with_filing.quotes()
    _assert_view_resolves(with_filing)


@pytest.mark.parametrize(
    ("text", "kept"),
    [
        ("Equity is negative.", True),
        ("Stock comp is 15% or more of revenue.", False),
        (None, False),
    ],
)
def test_build_text_with_figures_stays_out_of_the_view(text: str | None, kept: bool) -> None:
    assert (numberless(text) is not None) is kept


def test_one_prompt_names_every_section() -> None:
    body = read_prompt_file(PROMPT_PATH).body
    for key, _ in SECTIONS:
        assert f"**{key}**" in body
