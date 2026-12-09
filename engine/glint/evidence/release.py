"""Which exhibit is the press release, and its text as units (WT-65 step 3). Pure.

**Which exhibit.** Exhibit numbers vary (EX-99.1 usually, but EX-99, EX-99.01 or EX-99.2 too), so
the number never decides on its own. Three sources are read, the first that names one wins:

1. The 8-K's own exhibit list (Item 9.01): a line "99.1  Press release dated …" in the filer's
   words. This is the strongest: NVDA's list names 99.1 the press release and 99.2, 99.3 the CFO
   commentary and supplemental tables, whose text also says "press release".
2. The exhibit's description in the EDGAR filing index.
3. The exhibit's opening text ("FOR IMMEDIATE RELEASE", "News Release").

A source names an exhibit when it carries one of the configured markers ("press release", "news
release", "earnings release", ...). When none does, the 8-K has no press release item and a note
says which exhibits were read and why none counted: never a guess. When several exhibits match in
the winning source, the first in filing order wins and the note names the others.

**Text and offsets.** WT-24's `blocks.py` turns the exhibit into one plain text; every offset here
indexes that text, so `text[start:end]` is verbatim (docs/decisions/WT-24.md).

**Units** are what the guidance labeller reads, each a span of that text: each sentence of a
paragraph-like block (WT-24's sentence splitter), and each data-table row whole, cells joined by
tabs, since a guidance row ("Total revenue  $6.80 billion to $6.85 billion") is one statement.
A row with one cell, or with a cell longer than `layout_cell_chars`, is page layout, not data
(WMT sets its whole release in table cells): its cells are split into sentences like paragraphs.
A row's `context` is the last paragraph before its table, which says what the table is.
"""

import re
from dataclasses import dataclass

from glint.evidence.config import PressReleaseRules
from glint.filingtext.blocks import Block, DocText
from glint.filingtext.extract import sentences
from glint.filingtext.fetch import FetchedDocument


@dataclass(frozen=True)
class Exhibit:
    document: FetchedDocument
    doc: DocText | None  # None when it couldn't be fetched


@dataclass(frozen=True)
class ReleaseChoice:
    document: FetchedDocument | None  # the press release, or None
    reason: str  # what was found, in words
    also_matching: tuple[str, ...] = ()


def _marker(text: str, rules: PressReleaseRules) -> str | None:
    low = text.lower()
    for m in rules.markers:
        if m.lower() in low:
            return m
    return None


# One line of an 8-K's exhibit list: "99.1<tab>Press release …", "Exhibit 99.1 Press release …",
# "99 Target Corporation's News Release …". The number is the exhibit's: EX-99.1, EX-99.01, EX-99.
_LISTED = re.compile(
    r"^\s*(?:Exhibit\s+)?(99(?:\.\d{1,2})?)(?![\d.]\d)[\s:.\-–—]+(\S.*)$", re.I | re.S
)


def exhibit_list(primary: DocText) -> dict[str, str]:
    """The 8-K's own exhibit list: exhibit type ("EX-99.1") → the filer's description."""
    out: dict[str, str] = {}
    for b in primary.blocks:
        m = _LISTED.match(primary.text[b.start : b.end])
        if m is not None:
            out.setdefault(f"EX-{m.group(1)}", " ".join(m.group(2).split()))
    return out


def choose_release(
    exhibits: list[Exhibit], rules: PressReleaseRules, listed: dict[str, str] | None = None
) -> ReleaseChoice:
    """The press release among the EX-99 exhibits: named by the 8-K's exhibit list, else by the
    index description, else by the exhibit's opening text."""
    if not exhibits:
        return ReleaseChoice(None, "no EX-99 exhibit in the filing index")
    readable = [ex for ex in exhibits if ex.doc is not None]
    seen = [
        f"{ex.document.type} {ex.document.name}: not fetched ({ex.document.missing})"
        for ex in exhibits
        if ex.doc is None
    ]
    listed = listed or {}
    # The list and the index name an exhibit without its text, so they are read for every
    # exhibit, fetched or not; the opening text only for those fetched.
    sources: list[tuple[str, list[Exhibit], dict[str, str]]] = [
        (
            "the 8-K's exhibit list",
            exhibits,
            {ex.document.name: listed.get(ex.document.type.upper(), "") for ex in exhibits},
        ),
        (
            "its index description",
            exhibits,
            {ex.document.name: ex.document.description for ex in exhibits},
        ),
        (
            f"its first {rules.opening_chars:,} characters",
            readable,
            {
                ex.document.name: (ex.doc.text[: rules.opening_chars] if ex.doc else "")
                for ex in readable
            },
        ),
    ]
    for where, pool, texts in sources:
        matched = [
            (ex, m) for ex in pool if (m := _marker(texts[ex.document.name], rules)) is not None
        ]
        if matched:
            first, found = matched[0]
            d = first.document
            if first.doc is None:
                # The release is named but couldn't be read: say so, never fall back to another
                # exhibit whose text merely mentions a press release.
                return ReleaseChoice(
                    None,
                    f'{d.type} {d.name} is named "{found}" in {where} but was not fetched'
                    f" ({d.missing}); retried on the next run",
                )
            why = f'{d.type} {d.name}: "{found}" in {where}'
            others = tuple(f"{ex.document.type} {ex.document.name}" for ex, _ in matched[1:])
            return ReleaseChoice(d, why, others)
    seen += [f"{ex.document.type} {ex.document.name}" for ex in readable]
    return ReleaseChoice(
        None,
        "no exhibit is named a press release by the 8-K's exhibit list, the index or its opening"
        " text: " + "; ".join(seen),
    )


@dataclass(frozen=True)
class Unit:
    n: int  # position among the release's units, from 0
    start: int
    end: int
    row: bool
    context: tuple[int, int] | None  # for a row: the paragraph before its table


_EXHIBIT_LABEL = re.compile(r"^\s*(?:EX(?:hibit)?[\s.-]*)?99(?:\.\d{1,2})?\s*$", re.I)


def headline(doc: DocText) -> tuple[int, int] | None:
    """The release's title: its largest-type block, bold first among equals; failing sizes, its
    first bold block. A bare exhibit label ("EXHIBIT 99.1") is never the title."""
    blocks = [
        b
        for b in doc.blocks
        if b.kind != "row"
        and b.end > b.start
        and not _EXHIBIT_LABEL.match(doc.text[b.start : b.end])
    ]
    sized = [b for b in blocks if b.font_size is not None]
    if sized:
        best = max(sized, key=lambda b: (b.font_size or 0.0, b.bold, -b.start))
        return best.start, best.end
    bold = next((b for b in blocks if b.bold), None)
    return (bold.start, bold.end) if bold else None


def _is_table_row(b: Block, layout_cell_chars: int) -> bool:
    """A data row: two or more cells, none longer than `layout_cell_chars`. Anything else is a
    layout table (one cell, or paragraphs in cells, as in WMT's release) and reads as prose."""
    return len(b.cells) >= 2 and all(c.end - c.start <= layout_cell_chars for c in b.cells)


def units(doc: DocText, layout_cell_chars: int) -> list[Unit]:
    """Every sentence and data-table row of the release, in document order."""
    out: list[Unit] = []
    last_para: tuple[int, int] | None = None

    def prose(start: int, end: int) -> None:
        nonlocal last_para
        for s, e in sentences(doc.text, start, end):
            if e > s:
                out.append(Unit(len(out), s, e, False, None))
        last_para = (start, end)

    for b in doc.blocks:
        if b.end <= b.start:
            continue
        if b.kind != "row":
            prose(b.start, b.end)
        elif _is_table_row(b, layout_cell_chars):
            out.append(Unit(len(out), b.start, b.end, True, last_para))
        else:
            for c in b.cells or ():
                prose(c.start, c.end)
            if not b.cells:
                prose(b.start, b.end)
    return out
