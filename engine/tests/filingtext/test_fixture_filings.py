"""Brief acceptance: a 10-K (AAPL), an integrated 20-F (ASML), a 20-F with Items (TSM) and a 40-F
(NTR), plus a 10-Q, from real trimmed filings. Every excerpt is verbatim at its offsets."""

from collections.abc import Iterator
from itertools import pairwise

import pytest

from glint.filingtext.models import Excerpt, FilingText
from tests.filingtext.conftest import FIXTURES, Extracted


def _excerpts(ft: FilingText) -> Iterator[tuple[str, Excerpt]]:
    if ft.one_liner is not None:
        yield "one_liner", ft.one_liner
    for r in ft.risk_headings:
        yield "risk_heading", r.excerpt
    for c in ft.customers or []:
        yield "customer", c.excerpt
        for p in c.percents:
            yield "customer percent", p
    for e in ft.expiries or []:
        yield "expiry", e.excerpt
        yield "expiry date", e.date


@pytest.mark.parametrize("name", FIXTURES)
def test_every_excerpt_is_verbatim_at_its_offsets(
    extracted: dict[str, Extracted], name: str
) -> None:
    e = extracted[name]
    ft = e.result
    texts = {d.name: e.text(d.name) for d in ft.documents if d.read}
    sections = {s.key: s for s in ft.sections}
    seen = 0
    for kind, x in _excerpts(ft):
        seen += 1
        assert x.accession == ft.accession, kind
        assert x.document in texts, kind
        assert 0 <= x.start < x.end <= len(texts[x.document]), kind
        assert texts[x.document][x.start : x.end] == x.text, (kind, x.start)
        assert x.section is not None, kind
        sec = sections[x.section]
        assert sec.document == x.document and sec.start <= x.start < sec.end, (kind, x.section)
    assert seen > 0
    for s in ft.sections:  # section titles are verbatim too
        assert texts[s.document][s.start : s.body_start] == s.title
        assert s.start < s.body_start <= s.end


@pytest.mark.parametrize("name", FIXTURES)
def test_sections_are_ordered_and_disjoint(extracted: dict[str, Extracted], name: str) -> None:
    ft = extracted[name].result
    keys = [s.key for s in ft.sections]
    assert len(keys) == len(set(keys))
    by_doc: dict[str, list[tuple[int, int]]] = {}
    for s in ft.sections:
        by_doc.setdefault(s.document, []).append((s.start, s.end))
    for spans in by_doc.values():
        for (_, end), (start, _) in pairwise(spans):
            assert end <= start


def test_10k_items_skip_the_table_of_contents(extracted: dict[str, Extracted]) -> None:
    ft = extracted["AAPL-10-K"].result
    keys = [s.key for s in ft.sections]
    assert keys[:4] == ["1", "1A", "1B", "1C"] and keys[-1] == "16"
    assert len(keys) == 23
    item1 = ft.sections[0]
    assert item1.title == "Item 1. Business"
    assert item1.start == 8488  # the heading, not the contents row at 5190
    assert all(s.mode == "item" for s in ft.sections)
    assert ft.sections[-1].title == "Item 16. Form 10-K Summary"  # not its contents row


def test_10k_extracts(extracted: dict[str, Extracted]) -> None:
    ft = extracted["AAPL-10-K"].result
    assert ft.one_liner is not None and ft.one_liner.section == "1"
    assert ft.one_liner.text == (
        "The Company designs, manufactures and markets smartphones, personal computers, "
        "tablets, wearables and accessories, and sells a variety of related services."
    )
    heads = ft.risk_headings
    assert len(heads) == 33 and all(h.excerpt.section == "1A" for h in heads)
    assert (heads[0].excerpt.text, heads[0].level) == ("Macroeconomic and Industry Risks", 1)
    assert heads[1].level == 2
    assert heads[1].excerpt.text.startswith("The Company’s operations and performance depend")
    assert ft.customers is not None and ft.expiries is not None and ft.keywords is not None
    assert [[p.text for p in c.percents] for c in ft.customers] == [["10%", "13%", "12%"]]
    assert "one customer that represented 10% or more" in ft.customers[0].excerpt.text
    assert [x.date.text for x in ft.expiries] == ["December 31, 2027", "November 24, 2025"]
    kw = {k.keyword: k for k in ft.keywords}
    assert kw["tariff"].total > 0 and set(kw["tariff"].by_section) <= {s.key for s in ft.sections}


def test_10q_keys_carry_the_part(extracted: dict[str, Extracted]) -> None:
    ft = extracted["AAPL-10-Q"].result
    assert [s.key for s in ft.sections] == [
        "I-1", "I-2", "I-3", "I-4", "II-1", "II-1A", "II-2", "II-3", "II-4", "II-5", "II-6",
    ]  # fmt: skip
    assert ft.one_liner is None and ft.one_liner_null_reason == "not_in_form"
    assert ft.risk_headings and all(h.excerpt.section == "II-1A" for h in ft.risk_headings)


def test_20f_with_items(extracted: dict[str, Extracted]) -> None:
    ft = extracted["TSM-20-F"].result
    keys = [s.key for s in ft.sections]
    assert keys[:6] == ["1", "2", "3", "4", "4A", "5"] and keys[-1] == "19"
    # A line of running text that starts "Item 16G as well as ..." is not the heading.
    g = next(s for s in ft.sections if s.key == "16G")
    assert g.title.endswith("CORPORATE GOVERNANCE")
    assert ft.one_liner is not None and ft.one_liner.section == "4"
    assert ft.one_liner.text.startswith("We offer a comprehensive range of wafer fabrication")
    assert len(ft.risk_headings) == 26
    assert all(h.excerpt.section == "3" for h in ft.risk_headings)
    largest = [
        c for c in ft.customers or [] if [p.text for p in c.percents] == ["25%", "22%", "19%"]
    ]
    assert largest and "Our largest customer" in largest[0].excerpt.text


def test_integrated_20f_splits_by_headings(extracted: dict[str, Extracted]) -> None:
    ft = extracted["ASML-20-F"].result
    assert all(s.mode == "heading" for s in ft.sections)
    risk = next(s for s in ft.sections if s.title == "Risk factors")
    heads = [h.excerpt.text for h in ft.risk_headings]
    assert len(heads) == 29 and "We face intense competition" in heads
    assert all(risk.start <= h.excerpt.start for h in ft.risk_headings)
    assert not any("(continued)" in h for h in heads)  # running headers never count
    assert ft.one_liner is not None and ft.one_liner.text.startswith("ASML’s")


def test_40f_reads_its_ex99_reports_only(extracted: dict[str, Extracted]) -> None:
    ft = extracted["NTR-40-F"].result
    read = {d.type: (d.read, d.reason) for d in ft.documents}
    assert [t for t, (r, _) in read.items() if r] == ["40-F", "EX-99.1", "EX-99.2", "EX-99.3"]
    assert read["EX-99.1"][1] == "opening text names 'annual information form'"
    assert read["EX-99.4"] == (False, "opening text names 'consent'")
    assert read["EX-99.5"] == (False, "opening text names 'certification'")
    assert read["EX-99.10"][0] is False
    assert ft.one_liner is not None
    assert ft.one_liner.text == "We are a leading global provider of crop inputs and services."
    assert ft.one_liner.document == "d56746dex991.htm"
    assert ft.one_liner.section is not None and ft.one_liner.section.startswith("EX-99.1/")
    assert len(ft.risk_headings) == 22
    assert ft.risk_headings[0].excerpt.text.startswith("Competition and macroeconomic")
