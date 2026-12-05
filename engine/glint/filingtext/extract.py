"""Excerpts from sectioned text (WT-24 step 3). Pure.

Every function returns spans of a document's text; callers slice the text to build excerpts, so
an excerpt can't drift from its offsets.

- Paragraph runs: one plain paragraph is one block, except where a filing sets each printed line
  as its own block (PDF conversions such as TSM's 20-F): a block that doesn't end a sentence runs
  on into the next plain block. Runs never cross page furniture. A table cell is its own run.
- Sentences: split after . ! ? (and any closing quote) followed by space and a capital or digit,
  except after a known abbreviation or a single-letter initial.
- One-liner: the first sentence of the first plain paragraph of at least `min_words` words in
  the business section.
- Risk-factor headings: emphasised (bold or italic) runs in the risk section. When the section
  has bold-italic headings, bold-only ones group them (level 1).
- Customers: sentences naming a customer, a share verb and a percentage at or above
  `customers.min_percent`.
- Expiries: sentences with an expiry word and a date phrase.
- Keywords: whole-word hits per section, not counting hits in boilerplate sentences or furniture.
"""

import re
from bisect import bisect_right
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field

from glint.filingtext.blocks import DocText
from glint.filingtext.config import FilingTextConfig
from glint.filingtext.models import NullReason
from glint.filingtext.sections import Section

_ENDS_SENTENCE = re.compile(r"[.!?:;][\"”’)\]]*$")
_BOUNDARY = re.compile(r"[.!?][\"”’)\]]*(?=\s+[\"“‘(\[]?[A-Z0-9])")
_TOKEN_BEFORE = re.compile(r"([A-Za-z][A-Za-z.]*)$")
_ABBREVIATIONS = frozenset({
    "inc", "corp", "co", "ltd", "no", "nos", "u.s", "u.k", "e.g", "i.e", "mr", "mrs", "ms", "dr",
    "st", "vs", "approx", "jr", "sr", "n.v", "s.a", "plc", "l.p", "llc", "b.v", "fig", "sec",
    "art", "pp", "u.s.a", "jan", "feb", "mar", "apr", "jun", "jul", "aug", "sep", "sept", "oct",
    "nov", "dec", "etc", "cf", "al", "ref", "dept", "est", "govt", "intl", "mfg", "mt", "ft",
})  # fmt: skip
_NUMBERING = re.compile(r"^(?:\d+(?:\.\d+)*[A-Za-z]?|[A-Za-z]\.|[ivxIVX]+\.)\s*[–—\-.):|]?\s*")
_SPACES = re.compile(r"\s+")
_CONTINUED = re.compile(r"\(continued\)\s*$", re.IGNORECASE)
_PERCENT = re.compile(r"(\d{1,3}(?:\.\d+)?)\s?(?:%|percent\b|per cent\b)", re.IGNORECASE)
_SHARE_VERB = re.compile(
    r"\b(?:accounted|accounts|accounting|represented|represents|representing|comprised|"
    r"comprises|contributed|contributes|made up|generated)\b",
    re.IGNORECASE,
)
_MONTH = (
    r"(?:January|February|March|April|May|June|July|August|September|October|November|December"
    r"|Jan\.|Feb\.|Mar\.|Apr\.|Jun\.|Jul\.|Aug\.|Sept?\.|Oct\.|Nov\.|Dec\.)"
)
_YEAR = r"(?:19|20)\d{2}"
_DATE = re.compile(
    rf"\b{_MONTH}\s+\d{{1,2}},?\s+{_YEAR}\b"
    rf"|\b\d{{1,2}}\s+{_MONTH}\s+{_YEAR}\b"
    rf"|\b{_MONTH}\s+{_YEAR}\b"
    rf"|\b(?:fiscal(?:\s+year)?|FY)\s*{_YEAR}\b"
    rf"|\b(?:in|through|until|by|before|after|from|between)\s+{_YEAR}\b"
)
_MAX_SENTENCE_CHARS = 1500  # a longer "sentence" is a run-on table or list, not a sentence


@dataclass(frozen=True)
class Run:
    start: int
    end: int
    plain: bool  # not bold or italic
    blocks: tuple[int, ...] = field(default=())


@dataclass(frozen=True)
class ReadDocument:
    """A document after blocks and sections: what the extractors read."""

    name: str
    type: str
    doc: DocText
    skip: frozenset[int]  # furniture block indexes
    sections: list[Section]  # keys already unique within the filing
    runs: list[Run]

    def section_at(self, pos: int) -> Section | None:
        starts = [s.start for s in self.sections]
        i = bisect_right(starts, pos) - 1
        if i >= 0 and pos < self.sections[i].end:
            return self.sections[i]
        return None


def paragraph_runs(doc: DocText, skip: frozenset[int]) -> list[Run]:
    runs: list[Run] = []
    prev_plain_block: int | None = None
    for i, b in enumerate(doc.blocks):
        if i in skip:
            prev_plain_block = None
            continue
        if b.kind == "row":
            prev_plain_block = None
            for c in b.cells:
                runs.append(Run(c.start, c.end, not (c.bold or c.italic), (i,)))
            continue
        plain = b.kind == "p" and not (b.bold or b.italic)
        if (
            plain
            and prev_plain_block == i - 1
            and runs
            and not _ENDS_SENTENCE.search(doc.text[runs[-1].start : runs[-1].end])
        ):
            last = runs[-1]
            runs[-1] = Run(last.start, b.end, True, (*last.blocks, i))
        else:
            runs.append(Run(b.start, b.end, plain, (i,)))
        prev_plain_block = i if plain else None
    return runs


def sentences(text: str, start: int, end: int) -> Iterator[tuple[int, int]]:
    """Sentence spans within text[start:end]."""
    pos = start
    chunk = text[start:end]
    for m in _BOUNDARY.finditer(chunk):
        dot = start + m.start()
        tok = _TOKEN_BEFORE.search(text, max(start, dot - 20), dot)
        if tok is not None:
            word = tok.group(1).lower().rstrip(".")
            if word in _ABBREVIATIONS or len(word) == 1:
                continue
        stop = start + m.end()
        yield pos, stop
        pos = stop
        while pos < end and text[pos].isspace():
            pos += 1
    if pos < end:
        yield pos, end


def normalize_title(title: str) -> str:
    t = _SPACES.sub(" ", title).strip()
    t = _NUMBERING.sub("", t).replace("’", "'")
    return t.lower()


def _title_matches(title: str, wanted: str) -> bool:
    t, w = normalize_title(title), wanted.replace("’", "'").lower()
    return t == w or t.startswith(w + " ") or t.startswith(w + ":")


def _runs_in(rd: ReadDocument, lo: int, hi: int) -> list[Run]:
    return [r for r in rd.runs if r.start >= lo and r.end <= hi]


# --- one-liner ----------------------------------------------------------------------------------


def business_ranges(
    docs: Sequence[ReadDocument], form: str, cfg: FilingTextConfig
) -> tuple[list[tuple[ReadDocument, Section]], NullReason | None]:
    """The sections that hold the business description, best first; or a null reason."""
    base = form.removesuffix("/A")
    primary = docs[0]
    if primary.sections and primary.sections[0].mode == "item":
        key = cfg.business_items.get(base)
        if key is None:
            return [], "not_in_form"
        found = [(primary, s) for s in primary.sections if s.key == key]
        return found, (None if found else "no_section")
    out: list[tuple[ReadDocument, Section]] = []
    for wanted in cfg.business_titles:
        for rd in docs:
            for s in rd.sections:
                if _title_matches(s.title, wanted) and (rd, s) not in out:
                    out.append((rd, s))
    return out, (None if out else "no_section")


def subject_pattern(cfg: FilingTextConfig, company_name: str | None) -> re.Pattern[str]:
    """A sentence that starts with the company as its subject: "We", "The Company", or the first
    word of its SEC name ("ASML", "Nutrien")."""
    subjects = [re.escape(s) for s in cfg.one_liner.subjects]
    if company_name:
        first = re.split(r"[\s,.]+", company_name.strip())[0]
        if len(first) >= 3:
            subjects.append(re.escape(first))
    return re.compile(r"^[\"“]?(?:" + "|".join(subjects) + r")\b", re.IGNORECASE)


def one_liner(
    ranges: list[tuple[ReadDocument, Section]],
    cfg: FilingTextConfig,
    company_name: str | None = None,
) -> tuple[tuple[ReadDocument, Section, int, int] | None, NullReason | None]:
    """The first sentence with the company as its subject in the business section's paragraphs;
    failing that, the first sentence of its first paragraph. Skipped sentences (`skip`) never
    count."""
    rules = cfg.one_liner
    skip = [re.compile(p, re.IGNORECASE) for p in rules.skip]
    subject = subject_pattern(cfg, company_name)
    first: tuple[ReadDocument, Section, int, int] | None = None
    for rd, sec in ranges:
        for run in _runs_in(rd, sec.body_start, sec.extent_end):
            if not run.plain:
                continue
            text = rd.doc.text[run.start : run.end]
            if len(text.split()) < rules.min_words:
                continue
            for s, e in sentences(rd.doc.text, run.start, run.end):
                sent = rd.doc.text[s:e]
                if any(p.search(sent) for p in skip):
                    continue
                if subject.search(sent):
                    if e - s > rules.max_chars:
                        return None, "too_long"
                    return (rd, sec, s, e), None
                if first is None:
                    first = (rd, sec, s, e)
    if first is None:
        return None, "not_found"
    if first[3] - first[2] > rules.max_chars:
        return None, "too_long"
    return first, None


# --- risk-factor headings -----------------------------------------------------------------------


def risk_range(
    docs: Sequence[ReadDocument], form: str, cfg: FilingTextConfig
) -> tuple[tuple[ReadDocument, Section, int, int] | None, NullReason | None]:
    """(document, section, lo, hi) of the risk factors; or a null reason."""
    base = form.removesuffix("/A")
    primary = docs[0]
    if primary.sections and primary.sections[0].mode == "item":
        key = cfg.risk_items.get(base)
        if key is None:
            return None, "not_in_form"
        sec = next((s for s in primary.sections if s.key == key), None)
        if sec is None:
            return None, "no_section"
        if base != "20-F":
            return (primary, sec, sec.body_start, sec.end), None
        # A 20-F's risk factors are part D of Item 3: from its "Risk Factors" heading to the end.
        for b in primary.doc.blocks:
            if b.start < sec.body_start or b.start >= sec.end:
                continue
            text = primary.doc.block_text(b)
            if (b.bold or b.italic or b.kind == "h") and any(
                _title_matches(text, w) for w in cfg.risk_titles
            ):
                return (primary, sec, b.end, sec.end), None
        return None, "not_found"
    for wanted in cfg.risk_titles:
        for rd in docs:
            for s in rd.sections:
                if _title_matches(s.title, wanted):
                    return (rd, s, s.body_start, s.extent_end), None
    return None, "no_section"


def risk_headings(
    rd: ReadDocument, lo: int, hi: int, cfg: FilingTextConfig
) -> list[tuple[int, int, int]]:
    """(start, end, level) of each emphasised heading in [lo, hi)."""
    cands: list[tuple[int, int, bool, bool]] = []  # start, end, bold, italic
    chain = False  # the previous block was an emphasised heading line
    for i, b in enumerate(rd.doc.blocks):
        if b.end <= lo or b.start >= hi:
            continue
        if i in rd.skip:
            chain = False
            continue
        if b.kind == "row":
            chain = False
            for c in b.cells:
                if c.bold or c.italic:
                    cands.append((c.start, c.end, c.bold, c.italic))
            continue
        if not (b.bold or b.italic):
            chain = False
            continue
        if (
            chain
            and cands
            and cands[-1][2:] == (b.bold, b.italic)
            and rd.doc.text[cands[-1][1] : b.start] == "\n"
            and not _ENDS_SENTENCE.search(rd.doc.text[cands[-1][0] : cands[-1][1]])
        ):
            cands[-1] = (cands[-1][0], b.end, b.bold, b.italic)
        else:
            cands.append((b.start, b.end, b.bold, b.italic))
        chain = True
    out: list[tuple[int, int, bool, bool]] = []
    for s, e, bold, italic in cands:
        text = rd.doc.text[s:e]
        if e - s > cfg.risk_headings.max_chars or _CONTINUED.search(text):
            continue
        if not any(ch.isalpha() for ch in text):
            continue
        if any(_title_matches(text, w) for w in cfg.risk_titles):
            continue
        out.append((s, e, bold, italic))
    tiered = any(bold and italic for _, _, bold, italic in out)
    return [(s, e, 1 if tiered and bold and not italic else 2) for s, e, bold, italic in out]


# --- customers and expiries ---------------------------------------------------------------------


def _section_runs(rd: ReadDocument) -> Iterator[Run]:
    for r in rd.runs:
        if r.plain and rd.section_at(r.start) is not None:
            yield r


def customer_sentences(
    rd: ReadDocument, cfg: FilingTextConfig
) -> Iterator[tuple[int, int, list[tuple[int, int]]]]:
    """(start, end, percent spans) of each customer-concentration sentence."""
    words = re.compile(
        r"\b(?:" + "|".join(re.escape(w) for w in cfg.customers.words) + r")\b", re.IGNORECASE
    )
    exclude = [re.compile(p, re.IGNORECASE) for p in cfg.customers.exclude]
    text = rd.doc.text
    for run in _section_runs(rd):
        chunk = text[run.start : run.end]
        if not words.search(chunk) or not _PERCENT.search(chunk):
            continue
        for s, e in sentences(text, run.start, run.end):
            sent = text[s:e]
            if e - s > _MAX_SENTENCE_CHARS or not words.search(sent):
                continue
            # A customer, then its share: "our largest customer ... accounted for 22%".
            verb = _SHARE_VERB.search(sent)
            first = words.search(sent)
            if verb is None or first is None or first.start() > verb.start():
                continue
            if any(x.search(sent) for x in exclude):
                continue
            pcts = [
                m for m in _PERCENT.finditer(sent) if float(m.group(1)) >= cfg.customers.min_percent
            ]
            if pcts:
                yield s, e, [(s + m.start(), s + m.end()) for m in pcts]


def expiry_sentences(
    rd: ReadDocument, cfg: FilingTextConfig
) -> Iterator[tuple[int, int, int, int]]:
    """(start, end, date start, date end) of each sentence with an expiry word and a date."""
    words = re.compile(
        r"\b(?:" + "|".join(re.escape(w) for w in cfg.expiries.words) + r")\b", re.IGNORECASE
    )
    text = rd.doc.text
    for run in _section_runs(rd):
        chunk = text[run.start : run.end]
        if not words.search(chunk) or not _DATE.search(chunk):
            continue
        for s, e in sentences(text, run.start, run.end):
            sent = text[s:e]
            if e - s > _MAX_SENTENCE_CHARS or not words.search(sent):
                continue
            m = _DATE.search(sent)
            if m is not None:
                yield s, e, s + m.start(), s + m.end()


# --- keywords -----------------------------------------------------------------------------------


@dataclass
class _Count:
    total: int = 0
    skipped: int = 0
    by_section: dict[str, int] = field(default_factory=dict[str, int])


def keyword_counts(
    docs: Sequence[ReadDocument], cfg: FilingTextConfig
) -> list[tuple[str, int, dict[str, int], int]]:
    """(keyword, total, by section, boilerplate hits skipped), in config order."""
    boiler = [re.compile(p, re.IGNORECASE) for p in cfg.boilerplate]
    out: list[tuple[str, int, dict[str, int], int]] = []
    for kw in cfg.keywords:
        pattern = re.compile(r"\b" + re.escape(kw) + r"(?:s|es)?\b", re.IGNORECASE)
        count = _Count()
        for rd in docs:
            run_starts = [r.start for r in rd.runs]
            block_starts = [b.start for b in rd.doc.blocks]
            for m in pattern.finditer(rd.doc.text):
                sec = rd.section_at(m.start())
                if sec is None:
                    continue
                bi = bisect_right(block_starts, m.start()) - 1
                if bi in rd.skip:
                    continue
                if _in_boilerplate(rd, run_starts, m.start(), boiler):
                    count.skipped += 1
                    continue
                count.total += 1
                count.by_section[sec.key] = count.by_section.get(sec.key, 0) + 1
        out.append((kw, count.total, count.by_section, count.skipped))
    return out


def _in_boilerplate(
    rd: ReadDocument, run_starts: list[int], pos: int, boiler: list[re.Pattern[str]]
) -> bool:
    ri = bisect_right(run_starts, pos) - 1
    if ri < 0 or pos >= rd.runs[ri].end:
        return False
    run = rd.runs[ri]
    for s, e in sentences(rd.doc.text, run.start, run.end):
        if s <= pos < e:
            sent = rd.doc.text[s:e]
            return any(b.search(sent) for b in boiler)
    return False
