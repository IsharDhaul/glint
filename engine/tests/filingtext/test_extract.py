"""Extraction rules on small documents: sentences, one-liner, customers, expiries, keywords,
which 40-F exhibits count."""

from datetime import date

from glint.filingtext.config import load_config
from glint.filingtext.extract import normalize_title, sentences
from glint.filingtext.locate import FilingRef
from glint.filingtext.pipeline import (
    EXTRACTOR_VERSION,
    SourceDocument,
    exhibit_verdict,
    extract_filing,
    source_fingerprint,
)

CFG = load_config()


def _filing(form: str = "10-K") -> FilingRef:
    return FilingRef("0000000001", "0000000001-26-000001", form, date(2026, 1, 2), None, "a.htm")


def _tenk(business: str, risks: str = "", extra: str = "") -> bytes:
    # Distinct titles and bodies: text repeated four times would be page furniture.
    filler = "".join(f"<p><b>Item {k}. {t}</b></p><p>See {t.lower()} below.</p>"
                     for k, t in (("2", "Properties"), ("3", "Legal Proceedings"),
                                  ("4", "Mine Safety"), ("5", "Market")))  # fmt: skip
    return (
        f"<body><p><b>Item 1. Business</b></p>{business}"
        f"<p><b>Item 1A. Risk Factors</b></p>{risks}{filler}{extra}</body>"
    ).encode()


def test_sentences_respect_abbreviations_and_initials() -> None:
    text = "Apple Inc. sells in the U.S. and abroad. Dr. L. Reif joined in 2020. It grew 5.2% too."
    got = [text[s:e] for s, e in sentences(text, 0, len(text))]
    assert got == [
        "Apple Inc. sells in the U.S. and abroad.",
        "Dr. L. Reif joined in 2020.",
        "It grew 5.2% too.",
    ]


def test_normalize_title_drops_numbering_and_space() -> None:
    assert normalize_title("5 – Description of the\nbusiness") == "description of the business"
    assert normalize_title("5.10 Risk factors") == "risk factors"
    assert normalize_title("Our\nbusiness") == "our business"


def test_one_liner_prefers_the_company_as_subject_and_skips_incorporation() -> None:
    business = (
        "<p>Short intro.</p>"
        "<p>In 1965 an engineer predicted that chips would double in density every single year.</p>"
        "<p>The Company was incorporated in California in 1977 and is headquartered in Cupertino. "
        "The Company designs, manufactures and markets smartphones and personal computers worldwide. "
        "It also sells services.</p>"
    )
    ft = extract_filing(_filing(), [SourceDocument("a.htm", "10-K", _tenk(business))], CFG)
    assert ft.one_liner is not None
    assert ft.one_liner.text == (
        "The Company designs, manufactures and markets smartphones and personal computers worldwide."
    )
    assert ft.one_liner.section == "1"


def test_one_liner_null_reasons() -> None:
    ft = extract_filing(_filing(), [SourceDocument("a.htm", "10-K", _tenk("<p>Tiny.</p>"))], CFG)
    assert ft.one_liner is None and ft.one_liner_null_reason == "not_found"
    no_items = b"<body><p>Just a letter with no sections at all, nothing to read here.</p></body>"
    ft = extract_filing(_filing(), [SourceDocument("a.htm", "10-K", no_items)], CFG)
    assert ft.one_liner is None and ft.one_liner_null_reason == "no_section"
    assert ft.risk_headings == [] and ft.risk_headings_null_reason == "no_section"


def test_risk_headings_and_their_levels() -> None:
    risks = (
        "<p><b>Business Risks</b></p>"
        "<p><b><i>The Company depends on suppliers that may</i></b></p>"
        "<p><b><i>fail to deliver.</i></b></p>"
        "<p>Body text about suppliers.</p>"
        "<p><b><i>Competition is intense.</i></b></p><p>More body.</p>"
    )
    ft = extract_filing(_filing(), [SourceDocument("a.htm", "10-K", _tenk("", risks))], CFG)
    got = [(h.level, h.excerpt.text) for h in ft.risk_headings]
    assert got == [
        (1, "Business Risks"),
        (2, "The Company depends on suppliers that may\nfail to deliver."),  # two printed lines
        (2, "Competition is intense."),
    ]


def test_customers_need_a_customer_then_its_share() -> None:
    business = (
        "<p>Our largest customer accounted for 22% of net revenue in 2025, up from 19%.</p>"
        "<p>Customers in China represented 29% of net sales during the year.</p>"
        "<p>Hydrogen accounts for 20% of energy use, which supports customer integration.</p>"
        "<p>No single customer accounted for 10% or more of net sales.</p>"
        "<p>Our largest customer accounted for 4% of net sales.</p>"
    )
    ft = extract_filing(_filing(), [SourceDocument("a.htm", "10-K", _tenk(business))], CFG)
    assert ft.customers is not None
    assert [([p.text for p in c.percents], c.excerpt.text[:22]) for c in ft.customers] == [
        (["22%", "19%"], "Our largest customer a"),
        (["10%"], "No single customer acc"),
    ]


def test_expiries_need_a_word_and_a_date() -> None:
    business = (
        "<p>The patent expires on March 3, 2031, after which generics may enter.</p>"
        "<p>The lease will expire soon.</p>"
        "<p>Our credit facility matures in 2029 unless extended.</p>"
    )
    ft = extract_filing(_filing(), [SourceDocument("a.htm", "10-K", _tenk(business))], CFG)
    assert ft.expiries is not None
    assert [x.date.text for x in ft.expiries] == ["March 3, 2031", "in 2029"]
    for x in ft.expiries:
        assert x.excerpt.start <= x.date.start < x.date.end <= x.excerpt.end


def test_keywords_skip_boilerplate_and_text_outside_sections() -> None:
    business = (
        "<p>Tariffs raised our costs this year.</p>"
        "<p>Forward-looking statements about tariffs are subject to risks.</p>"
    )
    before = b"<p>Tariff mentioned on the cover.</p>"
    raw = _tenk(business).replace(b"<body>", b"<body>" + before)
    ft = extract_filing(_filing(), [SourceDocument("a.htm", "10-K", raw)], CFG)
    assert ft.keywords is not None
    tariff = next(k for k in ft.keywords if k.keyword == "tariff")
    assert (tariff.total, tariff.boilerplate_skipped, tariff.by_section) == (1, 1, {"1": 1})


def test_40f_exhibit_verdicts() -> None:
    rules = CFG.forty_f_exhibits
    assert exhibit_verdict("Exhibit 99.1 Nutrien Ltd. Annual Information Form", rules)[0]
    assert exhibit_verdict("Management’s Discussion and Analysis 2025", rules)[0]
    keep, why = exhibit_verdict("CONSENT OF AUDITORS ... consolidated financial statements", rules)
    assert (keep, why) == (False, "opening text names 'consent'")
    assert not exhibit_verdict("Mine safety disclosures", rules)[0]


def test_extraction_depends_on_code_and_config_version() -> None:
    ft = extract_filing(_filing(), [SourceDocument("a.htm", "10-K", _tenk(""))], CFG)
    version, cfg_fp, src_fp = ft.extractor_version.split("-")
    assert version == f"v{EXTRACTOR_VERSION}" and cfg_fp == CFG.fingerprint
    assert src_fp == source_fingerprint() and len(src_fp) == 8


def test_no_sections_means_null_lists_with_a_reason() -> None:
    raw = (
        b"<body><p>Our largest customer accounted for 30% of revenue. Litigation and "
        b"impairment in China. The lease expires on May 1, 2030.</p></body>"
    )
    ft = extract_filing(_filing(), [SourceDocument("a.htm", "10-K", raw)], CFG)
    assert ft.sections == []
    assert (ft.customers, ft.expiries, ft.keywords) == (None, None, None)
    assert ft.searched_null_reason == "no_section"


def test_exhibits_sharing_a_type_get_unique_keys() -> None:
    aif = (
        b"<body><p>Annual Information Form</p>"
        b'<p style="font-weight:bold;font-size:16pt">Risk factors</p>'
        b'<p style="font-size:9pt">We may lose customers to rivals in a downturn period.</p></body>'
    )
    sources = [
        SourceDocument("f.htm", "40-F", b"<body><p>Form 40-F</p></body>"),
        SourceDocument("a.htm", "EX-99", aif),
        SourceDocument("b.htm", "EX-99", aif),
    ]
    ft = extract_filing(_filing("40-F"), sources, CFG)
    keys = [s.key for s in ft.sections]
    assert keys == ["EX-99#1/H1", "EX-99#2/H1"] and len(set(keys)) == len(keys)


def test_a_missing_exhibit_is_reported_not_read() -> None:
    sources = [
        SourceDocument("f.htm", "40-F", b"<body><p>Form 40-F</p></body>"),
        SourceDocument("x.htm", "EX-99.1", None, "HTTP 404"),
    ]
    ft = extract_filing(_filing("40-F"), sources, CFG)
    info = ft.documents[1]
    assert (info.read, info.reason) == (False, "not fetched: HTTP 404")
