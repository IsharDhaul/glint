"""HTML to blocks and blocks to sections, on small hand-written documents."""

from glint.filingtext.blocks import html_to_doctext
from glint.filingtext.config import load_config
from glint.filingtext.sections import find_sections, furniture

RULES = load_config().sections


def test_text_is_what_a_reader_sees() -> None:
    html = """<html><head><title>t</title><style>p{}</style></head><body>
      <ix:header><ix:hidden>hidden fact 123</ix:hidden></ix:header>
      <p>Apple&nbsp;Inc.   designs
         <ix:nonFraction name="x">iPhone</ix:nonFraction>.</p>
      <div style="display:none">invisible</div>
      <p>one<br>two</p>
      <table><tr><td>Item 1.</td><td></td><td>Business</td><td>3</td></tr></table>
    </body></html>"""
    doc = html_to_doctext(html)
    assert doc.text == "Apple Inc. designs iPhone.\none\ntwo\nItem 1.\tBusiness\t3"
    assert "hidden" not in doc.text and "invisible" not in doc.text
    for b in doc.blocks:
        assert doc.text[b.start : b.end] == doc.block_text(b)
    row = doc.blocks[-1]
    assert row.kind == "row" and [doc.text[c.start : c.end] for c in row.cells] == [
        "Item 1.",
        "Business",
        "3",
    ]


def test_cell_offsets_survive_spaces_at_cell_edges() -> None:
    em = chr(0x2003)
    html = (
        f"<table><tr><td>{em}<b>Risk heading</b></td><td>12%{em}</td></tr>"
        f"<tr><td>{em}</td><td><b>Bold cell</b></td></tr></table><p>Next</p>"
    )
    doc = html_to_doctext(html)
    cells = [[doc.text[c.start : c.end] for c in b.cells] for b in doc.blocks if b.kind == "row"]
    assert cells == [["Risk heading", "12%"], ["Bold cell"]]
    assert doc.blocks[0].cells[0].bold and not doc.blocks[0].cells[1].bold


def test_item_numbers_never_take_three_digits_and_titles_can_start_with_a() -> None:
    html = _tenk().replace(
        "<p><b>Item 4. Mine Safety</b></p>",
        "<p><b>Item 4. A Note on Mine Safety</b></p><p>Item 405 of Regulation S-K applies</p>",
    )
    secs = find_sections(html_to_doctext(html), RULES, form="10-K")
    assert [s.key for s in secs] == ["1", "1A", "2", "3", "4"]
    assert secs[-1].title == "Item 4. A Note on Mine Safety"


def test_emphasis_and_size_are_inherited() -> None:
    html = """<body>
      <p style="font-weight:700;font-size:12pt">Bold <span>heading</span></p>
      <p>plain <b>partly</b> bold</p>
      <p><i><b>Both</b></i></p>
      <p style="font: italic bold 16px Arial">Shorthand</p>
    </body>"""
    b = html_to_doctext(html).blocks
    assert (b[0].bold, b[0].font_size) == (True, 12.0)
    assert not b[1].bold
    assert b[2].bold and b[2].italic
    assert b[3].bold and b[3].italic and b[3].font_size == 12.0


def test_unicode_spaces_trimmed_at_block_edges_only() -> None:
    doc = html_to_doctext("<p>\u2007\u2003ITEM\u20091. KEY\u2003</p>")
    assert doc.text == "ITEM\u20091. KEY"


def _tenk(toc_last_row_text: str = "") -> str:
    toc = "".join(
        f"<tr><td>Item {k}.</td><td>{t}</td><td>{n}</td></tr>"
        for n, (k, t) in enumerate(
            [
                ("1", "Business"),
                ("1A", "Risk Factors"),
                ("2", "Properties"),
                ("3", "Legal"),
                ("4", "Mine Safety"),
            ]
        )
    )
    body = "".join(
        f"<p><b>Item {k}. {t}</b></p><p>{t} text. " + "Long body sentence here. " * 20 + "</p>"
        for k, t in [
            ("1", "Business"),
            ("1A", "Risk Factors"),
            ("2", "Properties"),
            ("3", "Legal"),
            ("4", "Mine Safety"),
        ]
    )
    return f"<body><table>{toc}</table><p>{toc_last_row_text}</p>{body}</body>"


def test_longest_occurrence_beats_the_table_of_contents() -> None:
    doc = html_to_doctext(_tenk())
    secs = find_sections(doc, RULES, form="10-K")
    assert [s.key for s in secs] == ["1", "1A", "2", "3", "4"]
    assert all(s.title.startswith("Item ") and "\t" not in s.title for s in secs)


def test_a_long_gap_after_the_last_contents_row_never_wins() -> None:
    # The TOC's last row is followed by a long cover note, so its span is longer than the real
    # Item 4 section; item order still picks the heading after Item 3.
    doc = html_to_doctext(_tenk("Cover note. " * 400))
    secs = find_sections(doc, RULES, form="10-K")
    four = secs[-1]
    assert four.key == "4" and four.title == "Item 4. Mine Safety"


def test_20f_dotted_subitems_fold_into_their_item() -> None:
    items = [
        ("3", "Key Information"),
        ("4", "Information on the Company"),
        ("4.A", "History and Development"),
        ("4.B", "Business Overview"),
        ("4A", "Unresolved Staff Comments"),
        ("5", "Operating Review"),
        ("6", "Directors"),
    ]
    html = (
        "<body>"
        + "".join(f"<p><b>ITEM {k}. {t.upper()}</b></p><p>{'Text. ' * 30}</p>" for k, t in items)
        + "</body>"
    )
    secs = find_sections(html_to_doctext(html), RULES, form="20-F")
    assert [s.key for s in secs] == ["3", "4", "4A", "5", "6"]
    four = secs[1]
    assert "HISTORY AND DEVELOPMENT" in html_to_doctext(html).text[four.start : four.end]


def test_10q_items_are_keyed_by_part() -> None:
    parts = [("I", ["1", "2", "3", "4"]), ("II", ["1", "1A", "2"])]
    html = (
        "<body>"
        + "".join(
            f"<p><b>PART {p} — INFO</b></p>"
            + "".join(f"<p><b>Item {k}. Title {k}</b></p><p>{'Body. ' * 30}</p>" for k in ks)
            for p, ks in parts
        )
        + "</body>"
    )
    secs = find_sections(html_to_doctext(html), RULES, form="10-Q")
    assert [s.key for s in secs] == ["I-1", "I-2", "I-3", "I-4", "II-1", "II-1A", "II-2"]


def test_running_text_starting_with_item_is_not_a_heading() -> None:
    html = _tenk().replace(
        "</body>", "<p>Item 4 as well as other rules require us to say more than this.</p></body>"
    )
    secs = find_sections(html_to_doctext(html), RULES, form="10-K")
    assert secs[-1].title == "Item 4. Mine Safety"


def test_without_items_sections_split_by_headings() -> None:
    footer = '<p style="font-size:8pt">Annual Report 2025 | {n}</p>'
    pages = [("Our business", 24), ("What we make", 12), ("Risk factors", 24)]
    html = (
        "<body>"
        + "".join(
            f'<p style="font-weight:bold;font-size:{size}pt">{title}</p>'
            f'<p style="font-size:10pt">{"Body text. " * 40}</p>'
            + footer.format(n=i) * 2
            + f'<p style="font-size:14pt">{title} (continued)</p>'
            for i, (title, size) in enumerate(pages)
        )
        + "</body>"
    )
    doc = html_to_doctext(html)
    skip = furniture(doc, RULES)
    secs = find_sections(doc, RULES, form="20-F", skip=skip)
    assert [(s.key, s.title, s.mode) for s in secs] == [
        ("H1", "Our business", "heading"),
        ("H2", "What we make", "heading"),
        ("H3", "Risk factors", "heading"),
    ]
    # "Our business" (24 pt) extends over its 12 pt sub-section, up to "Risk factors" (24 pt).
    assert secs[0].end == secs[1].start and secs[0].extent_end == secs[2].start
    assert all("Annual Report" not in s.title for s in secs)
