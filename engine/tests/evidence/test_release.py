"""Which exhibit is the press release, its headline, and its units (WT-65 step 3)."""

from pathlib import Path

import pytest

from glint.evidence.config import load_config
from glint.evidence.fetch import press_release
from glint.evidence.release import Exhibit, choose_release, exhibit_list, headline, units
from glint.filingtext.blocks import html_to_doctext
from glint.filingtext.fetch import FetchedDocument, FetchedFiling
from tests.evidence.conftest import unpack_text_fixtures

CFG = load_config()
RELEASE_FIXTURES = (
    "ADBE-8-K-2026-06",
    "ADBE-8-K-7.01",
    "ADBE-8-K-2026-09",
    "AAPL-8-K-2026-07",
    "AAPL-8-K-2026-11",
    "LOW-8-K",
    "NVDA-8-K",
)


@pytest.fixture(scope="module")
def fixtures(tmp_path_factory: pytest.TempPathFactory) -> dict[str, FetchedFiling]:
    raw = tmp_path_factory.mktemp("raw")
    folders = unpack_text_fixtures(raw, (*RELEASE_FIXTURES, "AAPL-8-K-8.01"))
    return {k: FetchedFiling.from_folder(v) for k, v in folders.items()}


def _ex(type_: str, name: str, description: str, html: str | None) -> Exhibit:
    doc = None if html is None else html_to_doctext(html.encode())
    missing = "HTTP 404" if html is None else None
    return Exhibit(FetchedDocument(name, type_, description, missing), doc)


# --- which exhibit -------------------------------------------------------------------------------


def test_nvda_exhibit_list_beats_the_other_exhibits_text(
    fixtures: dict[str, FetchedFiling],
) -> None:
    """NVDA's 99.2 (CFO commentary) and 99.3 also say "press release" in their text; the 8-K's
    own list names 99.1 the press release."""
    pr = press_release(fixtures["NVDA-8-K"], CFG)
    assert pr.choice.document is not None
    assert (pr.choice.document.type, pr.choice.document.name) == ("EX-99.1", "q3fy27pr.htm")
    assert "the 8-K's exhibit list" in pr.choice.reason


@pytest.mark.parametrize(
    ("fixture", "name"),
    [
        ("ADBE-8-K-2026-09", "adbeex991q326.htm"),
        ("ADBE-8-K-7.01", "adbeex9918-k9826.htm"),
        ("AAPL-8-K-2026-11", "a8-kex991q4202609262026.htm"),
        ("LOW-8-K", "exhibit991-10302026.htm"),
    ],
)
def test_the_press_release_of_each_fixture(
    fixtures: dict[str, FetchedFiling], fixture: str, name: str
) -> None:
    pr = press_release(fixtures[fixture], CFG)
    assert pr.choice.document is not None and pr.choice.document.name == name


def test_an_8k_without_exhibits_has_no_release(fixtures: dict[str, FetchedFiling]) -> None:
    pr = press_release(fixtures["AAPL-8-K-8.01"], CFG)
    assert pr.doc is None and pr.choice.reason == "no EX-99 exhibit in the filing index"


def test_exhibit_list_reads_the_9_01_lines() -> None:
    primary = html_to_doctext(
        b"<p>Item 9.01 Financial Statements and Exhibits.</p>"
        b"<table><tr><td>99.1</td><td>Press release issued by Example Corp. on May 1</td></tr>"
        b"<tr><td>99.2</td><td>CFO Commentary</td></tr></table>"
        b"<p>Exhibit 99.01 - News release of the board</p>"
        b"<p>104 Cover Page Interactive Data File</p>"
    )
    assert exhibit_list(primary) == {
        "EX-99.1": "Press release issued by Example Corp. on May 1",
        "EX-99.2": "CFO Commentary",
        "EX-99.01": "News release of the board",
    }


def test_index_description_when_the_list_is_silent() -> None:
    exhibits = [
        _ex("EX-99.1", "a.htm", "CFO COMMENTARY", "<p>Commentary</p>"),
        _ex("EX-99.2", "b.htm", "PRESS RELEASE", "<p>Results</p>"),
    ]
    choice = choose_release(exhibits, CFG.press_release, {})
    assert choice.document is not None and choice.document.name == "b.htm"
    assert "its index description" in choice.reason


def test_opening_text_last_and_first_in_filing_order_wins() -> None:
    exhibits = [
        _ex("EX-99", "a.htm", "EX-99", "<p>FOR IMMEDIATE RELEASE</p><p>Example reports</p>"),
        _ex("EX-99.2", "b.htm", "EX-99.2", "<p>News Release</p>"),
    ]
    choice = choose_release(exhibits, CFG.press_release, {})
    assert choice.document is not None and choice.document.name == "a.htm"
    assert choice.also_matching == ("EX-99.2 b.htm",)


def test_no_marker_anywhere_is_no_release_never_a_guess() -> None:
    exhibits = [
        _ex("EX-99.1", "a.htm", "EX-99.1", "<p>Investor presentation</p>"),
        _ex("EX-99.2", "b.htm", "EX-99.2", None),
    ]
    choice = choose_release(exhibits, CFG.press_release, {})
    assert choice.document is None
    assert "EX-99.2 b.htm: not fetched (HTTP 404)" in choice.reason
    assert "EX-99.1 a.htm" in choice.reason


# --- headline and units --------------------------------------------------------------------------


def test_headline_skips_the_exhibit_label(fixtures: dict[str, FetchedFiling]) -> None:
    pr = press_release(fixtures["ADBE-8-K-7.01"], CFG)
    assert pr.doc is not None
    span = headline(pr.doc)
    assert span is not None
    assert pr.doc.text[span[0] : span[1]] == (
        "Adobe Announces Anil Chakravarthy to Become President and CEO"
    )


def test_guidance_rows_are_whole_units_with_their_table_context(
    fixtures: dict[str, FetchedFiling],
) -> None:
    pr = press_release(fixtures["ADBE-8-K-2026-09"], CFG)
    assert pr.doc is not None
    text = pr.doc.text
    by_text = {text[u.start : u.end]: u for u in pr.units(CFG)}
    row = by_text["Total revenue\t$26.576 billion to $26.626 billion"]
    assert row.row and row.context is not None
    assert text[row.context[0] : row.context[1]] == (
        "The following table summarizes Adobe’s updated FY2026 targets:"
    )


def test_layout_tables_split_into_sentences() -> None:
    long_cell = " ".join(["Revenue grew in every region this quarter."] * 10)
    doc = html_to_doctext(
        f"<table><tr><td>{long_cell}</td><td>We now expect sales up 5%. Margin flat.</td></tr>"
        f"</table><p>Guidance:</p><table><tr><td>Sales</td><td>$5 to $6</td></tr></table>".encode()
    )
    us = units(doc, CFG.guidance.layout_cell_chars)
    texts = [doc.text[u.start : u.end] for u in us]
    assert "We now expect sales up 5%." in texts and "Margin flat." in texts
    assert "Sales\t$5 to $6" in texts
    row = next(u for u in us if doc.text[u.start : u.end] == "Sales\t$5 to $6")
    assert row.row and row.context is not None
    assert doc.text[row.context[0] : row.context[1]] == "Guidance:"
    assert all(not u.row for u in us if u is not row)


@pytest.mark.parametrize("fixture", RELEASE_FIXTURES)
def test_units_are_spans_of_the_text_in_order(
    fixtures: dict[str, FetchedFiling], fixture: str
) -> None:
    """Every unit indexes the release's own text: non-empty, no leading or trailing space,
    disjoint, in document order, numbered 0.. — so `text[start:end]` is the verbatim unit."""
    pr = press_release(fixtures[fixture], CFG)
    assert pr.doc is not None
    text, us = pr.doc.text, pr.units(CFG)
    assert us and [u.n for u in us] == list(range(len(us)))
    prev_end = 0
    for u in us:
        assert prev_end <= u.start < u.end <= len(text)
        assert text[u.start : u.end] == text[u.start : u.end].strip()
        prev_end = u.end
    # The cached text is what a fresh parse of the same bytes gives (offsets are reproducible).
    doc_path: Path = fixtures[fixture].folder / pr.choice.document.name  # type: ignore[union-attr]
    assert html_to_doctext(doc_path.read_bytes()).text == text
