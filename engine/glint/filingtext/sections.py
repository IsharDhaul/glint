"""Blocks to sections (WT-24 step 2). Pure.

Item mode (10-K, 10-Q, 20-F with Items):
- A candidate is a short, heading-like block that starts with "Item N" (an optional letter:
  "1A", "16K"). A 10-Q key carries its part ("I-2", "II-1A"), from the last PART heading before it.
- A 20-F sub-item written with a dot ("4.A", "Item 4.A") is not a section: it folds into its
  item ("4"). "Item 4A" without the dot is the 20-F's own Item 4A.
- The same item usually appears twice: in the table of contents and as the real heading. The
  occurrence whose span (up to the next candidate of any item) is longest wins, taken in item
  order: an item's occurrence must start after the previous item's, so a long last TOC row can
  never beat the real heading.
- A section runs from its heading to the next chosen heading (the last one to the end).

Heading mode, when fewer than `min_item_sections` items are found (an integrated 20-F, a 40-F
exhibit): a bold block at least `heading_size_ratio` times the body font size starts a section.
Consecutive heading blocks of the same size form one title. Running headers and footers
(furniture) and "(continued)" titles never start a section. Sections don't overlap; each also
records its extent, up to the next heading at least as large, so "Our business" covers its whole
chapter when looking for the business description.
"""

import re
from collections import Counter
from dataclasses import dataclass
from typing import Literal

from glint.filingtext.blocks import Block, DocText
from glint.filingtext.config import SectionRules

_ITEM = re.compile(
    # "Item 4A" (letter, no dot) is its own item; "Item 4.A" (dot, then the letter at once) is a
    # sub-item; "Item 4. A Brief History" is Item 4. Never three digits ("Item 405 of S-K").
    r"^\s*(?:part\s+[ivx]+\s*[,.:\-–—]?\s*)?item[\s\u2000-\u200b]*(\d{1,2})(?!\d)"
    r"(?:(\.)([a-k])(?![a-z])|\s*([a-k])(?![a-z]))?",
    re.IGNORECASE,
)
_PART = re.compile(r"^\s*part\s+(i{1,3}|iv)\b(?!\w)", re.IGNORECASE)
_CONTINUED = re.compile(r"\(continued\)\s*$", re.IGNORECASE)
_DIGITS = re.compile(r"\d+")


@dataclass(frozen=True)
class Section:
    key: str  # "1A", "II-1A" (10-Q), "4" (20-F), "H7" (heading mode)
    title: str  # the heading, verbatim (text[start:body_start])
    start: int  # heading start offset in the document text
    body_start: int  # end of the heading
    end: int  # exclusive: where the next section starts
    mode: Literal["item", "heading"]
    extent: int = -1  # heading mode: up to the next heading at least as large; else `end`

    @property
    def extent_end(self) -> int:
        return self.end if self.extent < 0 else self.extent


def furniture(doc: DocText, rules: SectionRules) -> set[int]:
    """Indexes of blocks whose text (digits ignored) repeats `furniture_min_repeats` times or more:
    page headers, footers and page numbers."""
    keys = [_DIGITS.sub("#", doc.block_text(b)) for b in doc.blocks]
    counts = Counter(keys)
    return {i for i, k in enumerate(keys) if counts[k] >= rules.furniture_min_repeats}


def _item_key(m: re.Match[str]) -> tuple[str, bool]:
    """(key, is a dotted sub-item)."""
    number, sub_letter, letter = m.group(1), m.group(3), m.group(4)
    if sub_letter:
        return str(int(number)), True
    return f"{int(number)}{(letter or '').upper()}", False


def _heading_like(b: Block, text: str, rules: SectionRules) -> bool:
    if len(text) > rules.item_heading_max_chars:
        return False
    if b.kind in ("row", "h") or b.bold:
        return True
    letters = [c for c in text if c.isalpha()]
    if letters and all(c.isupper() for c in letters):
        return True
    # Plain text: a title after the label ("Item 2. Properties"), not a sentence that happens to
    # start with one ("Item 16G as well as NYSE Section 303A.11 requires ...").
    m = _ITEM.match(text)
    rest = (text[m.end() :] if m else text).lstrip(" .:-–—\t\u2000\u2001\u2002\u2003\u2009")
    if rest and not rest[0].isupper() and not rest[0].isdigit() and rest[0] not in '[“"(':
        return False
    return len(rest) <= rules.item_title_max_chars and not rest.rstrip().endswith(".")


def _order(key: str) -> tuple[int, int, str]:
    part, _, item = key.rpartition("-")
    part_n = {"": 0, "I": 1, "II": 2, "III": 3, "IV": 4}[part]
    m = re.match(r"(\d+)([A-Z]?)", item)
    assert m is not None
    return part_n, int(m.group(1)), m.group(2)


def item_sections(
    doc: DocText, rules: SectionRules, *, with_parts: bool, skip: set[int] | None = None
) -> list[Section]:
    skip = skip or set()
    cands: list[tuple[int, str, Block]] = []  # (start, key, block)
    part = ""
    for i, b in enumerate(doc.blocks):
        if i in skip:
            continue
        text = doc.block_text(b)
        pm = _PART.match(text)
        if pm and len(text) <= rules.item_heading_max_chars:
            part = pm.group(1).upper()
        m = _ITEM.match(text)
        if m is None or not _heading_like(b, text, rules):
            continue
        key, sub = _item_key(m)
        if sub:
            continue
        if with_parts:
            key = f"{part}-{key}" if part else key
        cands.append((b.start, key, b))
    if not cands:
        return []
    spans = [
        (cands[j + 1][0] if j + 1 < len(cands) else len(doc.text)) - cands[j][0]
        for j in range(len(cands))
    ]
    by_key: dict[str, list[int]] = {}
    for j, (_, key, _) in enumerate(cands):
        by_key.setdefault(key, []).append(j)
    chosen: list[tuple[int, str, Block]] = []
    floor = -1
    for key in sorted(by_key, key=_order):
        options = [j for j in by_key[key] if cands[j][0] > floor]
        if not options:
            continue
        best = max(options, key=lambda j: (spans[j], cands[j][0]))
        chosen.append(cands[best])
        floor = cands[best][0]
    out: list[Section] = []
    for n, (start, key, b) in enumerate(chosen):
        end = chosen[n + 1][0] if n + 1 < len(chosen) else len(doc.text)
        out.append(Section(key, doc.text[start : b.end], start, b.end, end, "item"))
    return out


def body_font_size(doc: DocText) -> float | None:
    weights: Counter[float] = Counter()
    for b in doc.blocks:
        if b.font_size is not None:
            weights[b.font_size] += b.end - b.start
    return weights.most_common(1)[0][0] if weights else None


def heading_sections(
    doc: DocText, rules: SectionRules, *, skip: set[int] | None = None
) -> list[Section]:
    skip = skip or set()
    body = body_font_size(doc)
    heads: list[tuple[int, int, float | None]] = []  # (start, end, size) of each title
    for i, b in enumerate(doc.blocks):
        if i in skip or b.kind == "row":
            continue
        text = doc.block_text(b)
        if len(text) > rules.heading_max_chars or _CONTINUED.search(text):
            continue
        if not any(c.isalpha() for c in text):
            continue
        big = (
            body is not None
            and b.font_size is not None
            and b.font_size >= rules.heading_size_ratio * body
        )
        if not ((b.kind == "h" or b.bold) and (big or (b.kind == "h" and body is None))):
            continue
        if heads and heads[-1][2] == b.font_size and _adjacent(doc, heads[-1][1], b.start):
            heads[-1] = (heads[-1][0], b.end, b.font_size)  # one title over several lines
        else:
            heads.append((b.start, b.end, b.font_size))
    out: list[Section] = []
    for n, (start, end, size) in enumerate(heads):
        stop = heads[n + 1][0] if n + 1 < len(heads) else len(doc.text)
        extent = next((h[0] for h in heads[n + 1 :] if (h[2] or 0) >= (size or 0)), len(doc.text))
        out.append(Section(f"H{n + 1}", doc.text[start:end], start, end, stop, "heading", extent))
    return out


def _adjacent(doc: DocText, end: int, start: int) -> bool:
    return doc.text[end:start] == "\n"


def find_sections(
    doc: DocText, rules: SectionRules, *, form: str, skip: set[int] | None = None
) -> list[Section]:
    """Item sections when the document has enough of them, otherwise heading sections."""
    items = item_sections(doc, rules, with_parts=form.startswith("10-Q"), skip=skip)
    if len(items) >= rules.min_item_sections:
        return items
    return heading_sections(doc, rules, skip=skip)
