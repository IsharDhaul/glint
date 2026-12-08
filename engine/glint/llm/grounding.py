"""Grounding: is a model's answer built only from what it was given? (principle 10, PLAN.md §4.5)

Pure functions. The gateway runs `check` on every parsed answer; any reason it returns sends the
answer back once with the reasons, and a second failure shows the plain view instead.

The checks, over every string in the answer ("prose") and the answer's own fields:

1. **Numbers.** Every figure in the prose must appear in the text the model was given (inputs and
   context, exactly as rendered into the prompt) or be the value of one of the answer's own number
   fields (a conviction, a size: choices the caller labels as choices). A figure is its digits plus
   what the text says about them: "$", a scale (K/M/B/T, "billion"), a unit (%, pp, pts, bps, x,
   d) and an explicit sign. The digits must match exactly ("$1.2B" doesn't match "$1.24B": the
   model may not round), and whatever the prose states must agree with the source ("$15.2B"
   doesn't match "15.2%", "+$3.40B" doesn't match "−$3.40B"). What the prose leaves out isn't
   checked: "1.24 billion" matches "$1.24B", and "$3.40B" matches "−$3.40B" (an unsigned
   restatement of a negative figure can't be told apart by its digits; see
   docs/decisions/WT-21.md). ISO dates must appear whole; a date's year may appear alone.
   Numbers glued to letters ("Q3", "FY2025", "Item 1A", "3rd") and form names ("10-K") are
   labels, not figures.
2. **Tickers.** Every all-caps token of 2–5 letters in the prose (optionally with a class, "BRK.B"),
   and any single letter written "$F" or "NYSE: F", that isn't a word in the inputs and isn't a
   common acronym (`NOT_TICKERS`) must resolve through the search index. Tokens joined by "&"
   ("SG&A", "S&P") aren't tickers. Fields named `ticker` or `…_tickers` are always checked.
   Without an index, such a token is rejected: it can't be shown to exist.
3. **Verdicts.** On the research surface, none of the configured verdict phrases may appear
   (principle 5: research asks questions; the fund makes calls). A verbatim quote of the inputs is
   exempt: a phrase lying wholly inside text in double quotes ("…" or “…”), or inside a field named
   `quote`/`…_quote`/`quotes`, passes when that text appears word for word in one of the strings
   the model read (whitespace may differ, case may not) and says more than the phrase itself.
   Quotation marks in prose must also open where a sentence of that string opens, so the quote
   carries the source's own subject: a fragment lifted from mid-sentence (`The shares "are
   undervalued".`) reads as Glint's words and is still a verdict. Everything outside the quote is
   still checked.
"""

import json
import re
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any, cast

from pydantic import BaseModel

from glint.contracts.enums import LlmSurface

TickerResolver = Callable[[str], bool]
"""True if a ticker exists, e.g. `lambda t: index.lookup(t) is not None` over the build's index."""

# Common upper-case words in financial prose that are not tickers. A lexicon, not a threshold; a
# token here is never looked up.
NOT_TICKERS = frozenset(
    """
    AI API ARPU ARR ASC AWS BPS CAC CAGR CAPEX CECL CEO CFO COO CTO CIK COGS COVID CPI CPU DCF DIO
    DPO DSO DTA DTL EBIT EBITDA EBITDAR EBT EDGAR EPS ERP ESG ESPP ETF EU EV FCF FDA FIFO FTC FX FY
    FYE GAAP GDP GMV GPU HQ IFRS IPO IR IRR IT LIBOR LIFO LLC LP LTM LTV MD MRQ NAV NII NIM NM NOI
    NOL NOPAT NYSE NASDAQ OCF OEM OK OPEX OTC PE PP PPE PSU QOQ RD ROA ROCE ROE ROIC ROI RPO RSU
    SAAS SBC SEC SGA SIC SKU SOFR SPAC TAM TTM UK UN US USA USD VAT VC VIE WACC XBRL YOY YTD
    AND OR NOT THE FOR WITH TO IN ON OF BY AT AS IS IT NO
    """.split()
)

_FORM_LABEL = re.compile(r"\b\d{1,2}-[A-Z]{1,2}\b")  # 10-K, 10-Q, 20-F, 40-F, 8-K
_ISO_DATE = re.compile(r"(?<!\d)\d{4}-\d{2}-\d{2}(?!\d)")
_NUMBER = re.compile(
    r"(?<![A-Za-z0-9.])"  # not glued to a label on the left ("Q3", "FY2025", "v1.2")
    r"(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)"
    r"(?![\d,]*\.?\d)"
)
_PREFIX = re.compile(r"(?:(?<![A-Za-z0-9])(?P<sign>[−+\-]))?(?P<usd>\$)?$")
_SCALE_AFTER = re.compile(
    r"\s?(?P<word>thousand|million|billion|trillion)\b"
    r"|(?P<abbr>bn|mn|tn|[KMBT]|[kmb])(?![A-Za-z])"
)
_UNIT_AFTER = re.compile(
    r"(?P<x>x)(?![A-Za-z])"
    r"|\s?(?P<unit>%|percentage points?|percent|pp|pts?|bps?|d)(?![A-Za-z])"
)
_ORDINAL_AFTER = re.compile(r"(?:st|nd|rd|th)(?![A-Za-z])")
_SCALES = {
    "thousand": "K", "million": "M", "billion": "B", "trillion": "T",
    "k": "K", "m": "M", "b": "B", "t": "T", "bn": "B", "mn": "M", "tn": "T",
}  # fmt: skip
_UNITS = {
    "%": "%", "percent": "%", "percentage point": "pp", "percentage points": "pp", "pp": "pp",
    "pt": "pts", "pts": "pts", "bp": "bps", "bps": "bps", "d": "d",
}  # fmt: skip
_SIGNS = {"−": "-", "-": "-", "+": "+"}
_TICKER = re.compile(r"(?<![A-Za-z0-9$.&])\$?([A-Z]{2,5}(?:[.\-][A-Z])?)(?![A-Za-z0-9&])")
_ONE_LETTER_TICKER = re.compile(r"(?:\$|\b(?:NYSE|NASDAQ|Nasdaq):\s?)([A-Z])(?![A-Za-z0-9&])")
_WORD = re.compile(r"[A-Za-z][A-Za-z0-9.\-]*")


@dataclass(frozen=True)
class GroundingRules:
    surface: LlmSurface
    verdict_phrases: tuple[str, ...] = ()
    resolve_ticker: TickerResolver | None = None


@dataclass(frozen=True)
class Field:
    path: str
    value: Any


@dataclass(frozen=True)
class Figure:
    """A number as written: its digits (unsigned) and whatever the text says about them."""

    text: str
    value: Decimal
    sign: str | None = None  # "-" or "+" when written
    usd: bool | None = None  # True when "$" is written
    scale: str | None = None  # K, M, B, T
    unit: str | None = None  # %, pp, pts, bps, x, d

    def matches(self, source: "Figure") -> bool:
        """This prose figure agrees with a source figure on everything the prose states."""
        if self.value != source.value:
            return False
        for mine, theirs in (
            (self.usd, source.usd),
            (self.scale, source.scale),
            (self.unit, source.unit),
        ):
            if mine is not None and mine != theirs:
                return False
        if self.sign == "-" and source.sign != "-":
            return False
        return not (self.sign == "+" and source.sign == "-")


def walk(value: object, path: str = "") -> Iterator[Field]:
    """Every leaf of a dumped answer with its path, e.g. `sections[2].text`."""
    if isinstance(value, Mapping):
        for k, v in cast(Mapping[object, object], value).items():
            yield from walk(v, f"{path}.{k}" if path else str(k))
    elif isinstance(value, list | tuple):
        for i, v in enumerate(cast(Sequence[object], value)):
            yield from walk(v, f"{path}[{i}]")
    else:
        yield Field(path, value)


def _canon(digits: str) -> Decimal | None:
    try:
        return abs(Decimal(digits.replace(",", ""))).normalize()
    except InvalidOperation:
        return None


def _figure(text: str, m: re.Match[str]) -> Figure | None:
    """The figure at a number match, or None when the number is a label ("1A", "3rd", "5yr")."""
    value = _canon(m.group(1))
    if value is None:
        return None
    pre = _PREFIX.search(text[max(0, m.start() - 2) : m.start()])
    pos, scale, unit = m.end(), None, None
    if (sc := _SCALE_AFTER.match(text, pos)) is not None:
        scale = _SCALES[(sc.group("word") or sc.group("abbr")).lower()]
        pos = sc.end()
    if (u := _UNIT_AFTER.match(text, pos)) is not None:
        unit = "x" if u.group("x") else _UNITS[u.group("unit").lower()]
        pos = u.end()
    if pos == m.end() and (
        _ORDINAL_AFTER.match(text, pos) or (pos < len(text) and text[pos].isalpha())
    ):
        return None  # glued to letters that are neither a scale nor a unit
    return Figure(
        text=text[m.start() : pos].strip(),
        value=value,
        sign=_SIGNS.get(pre.group("sign") or "") if pre else None,
        usd=True if pre is not None and pre.group("usd") else None,
        scale=scale,
        unit=unit,
    )


def figures(text: str) -> list[Figure | str]:
    """The figures in a text: ISO dates whole (as strings), then numbers that aren't labels."""
    found: list[Figure | str] = list(_ISO_DATE.findall(text))
    rest = _FORM_LABEL.sub(" ", _ISO_DATE.sub(" ", text))
    for m in _NUMBER.finditer(rest):
        if (f := _figure(rest, m)) is not None:
            found.append(f)
    return found


def allowed_figures(
    source_text: str, numbers: list[float]
) -> tuple[dict[Decimal, list[Figure]], set[str]]:
    """Every figure the prose may use, by value, and every ISO date."""
    by_value: dict[Decimal, list[Figure]] = {}
    dates: set[str] = set()

    def add(f: Figure) -> None:
        by_value.setdefault(f.value, []).append(f)

    for tok in figures(source_text):
        if isinstance(tok, str):
            dates.add(tok)
            if (year := _canon(tok[:4])) is not None:  # "in 2025"; never a bare month or day
                add(Figure(tok[:4], year))
        else:
            add(tok)
    for n in numbers:
        if (c := _canon(repr(float(n)))) is not None:
            add(Figure(repr(n), c, sign="-" if n < 0 else None))
    return by_value, dates


def _is_ticker_field(path: str) -> bool:
    leaf = re.sub(r"\[\d+\]$", "", path).rsplit(".", 1)[-1]
    return leaf == "ticker" or leaf.endswith("_ticker") or leaf.endswith("tickers")


def _verdict_patterns(phrases: tuple[str, ...]) -> list[tuple[str, re.Pattern[str]]]:
    out: list[tuple[str, re.Pattern[str]]] = []
    for p in phrases:
        words = [re.escape(w) for w in p.split()]
        pattern = r"(?<![A-Za-z])" + r"[\s\-]+".join(words) + r"(?![A-Za-z])"
        out.append((p, re.compile(pattern, re.IGNORECASE)))
    return out


# --- the verbatim-quote exemption (verdicts only) ------------------------------------------------

_QUOTED = (re.compile(r'"([^"]+)"'), re.compile(r"“([^”]+)”"))
_JSON_STRING = re.compile(r'"((?:[^"\\]|\\.)*)"')
_SPACE = re.compile(r"\s+")
_LETTER = re.compile(r"[A-Za-z]")
# What comes before a sentence: nothing, or a sentence's closing mark (and any closing quote or
# bracket after it), then whitespace. A shape rule, not a threshold.
_SENTENCE_OPENS = re.compile(r"(?:^|[.?!:;][\"”’)\]]*)\s*$")


def _collapse(text: str) -> str:
    return _SPACE.sub(" ", text).strip()


def _quotable(source_text: str) -> list[str]:
    """What a verbatim quote may come from, whitespace collapsed: every string the model read (the
    JSON string literals of the rendered inputs, unescaped, so a filing's own quotation marks and
    line breaks read as written). Each one on its own: the rendered text as a whole isn't listed,
    so a quote can't run from one string across the JSON between them into the next."""
    out: list[str] = []
    for m in _JSON_STRING.finditer(source_text):
        try:
            out.append(_collapse(json.loads(m.group(0))))
        except ValueError:
            continue
    return out


def _is_quote_field(path: str) -> bool:
    leaf = re.sub(r"\[\d+\]$", "", path).rsplit(".", 1)[-1]
    return leaf in ("quote", "quotes") or leaf.endswith(("_quote", "_quotes"))


def _verbatim(quote: str, quotable: list[str], *, sentence_start: bool = False) -> bool:
    """`quote` appears word for word in one string the model read; with `sentence_start`, at a
    place where a sentence of that string starts (the string's start, or after . ? ! : ;)."""
    q = _collapse(quote)
    if not q:
        return False
    for s in quotable:
        at = s.find(q)
        while at != -1:
            if not sentence_start or _SENTENCE_OPENS.search(s[:at]):
                return True
            at = s.find(q, at + 1)
    return False


def _quote_spans(f: Field, quotable: list[str]) -> list[tuple[int, int]]:
    """Spans of a prose field that are verbatim quotes of what the model read. A quote field is a
    quote by its name (an evidence span may start mid-sentence); quotation marks in prose must
    open where a sentence of the source opens, so the source's subject comes with the phrase."""
    text = cast(str, f.value)
    if _is_quote_field(f.path):
        inner = text.strip().strip('"“”')
        start = text.find(inner)
        return [(start, start + len(inner))] if _verbatim(inner, quotable) else []
    return [
        (m.start(1), m.end(1))
        for pattern in _QUOTED
        for m in pattern.finditer(text)
        if _verbatim(m.group(1), quotable, sentence_start=True)
    ]


def _quoted(m: re.Match[str], text: str, spans: list[tuple[int, int]]) -> bool:
    """A verdict match lies wholly inside a verbatim quote that says more than the phrase."""
    for start, end in spans:
        if start <= m.start() and m.end() <= end:
            rest = text[start : m.start()] + text[m.end() : end]
            if _LETTER.search(rest):
                return True
    return False


def check(answer: BaseModel, source_text: str, rules: GroundingRules) -> list[str]:
    """Reasons the answer isn't grounded; empty when it is. `source_text` is what the model read."""
    leaves = list(walk(answer.model_dump(mode="json")))
    prose = [f for f in leaves if isinstance(f.value, str) and not _is_ticker_field(f.path)]
    numbers = [
        float(f.value)
        for f in leaves
        if isinstance(f.value, int | float) and not isinstance(f.value, bool)
    ]
    reasons: list[str] = []

    by_value, dates = allowed_figures(source_text, numbers)
    for f in prose:
        for tok in figures(f.value):
            if isinstance(tok, str):
                if tok not in dates:
                    reasons.append(f"invented date {tok} in {f.path}: not in the inputs")
            elif not any(tok.matches(src) for src in by_value.get(tok.value, [])):
                reasons.append(
                    f"invented number {tok.text} in {f.path}: not in the inputs or the answer's "
                    "number fields"
                )

    known_words = {w.upper() for w in _WORD.findall(source_text)}

    def unknown(ticker: str) -> bool:
        t = ticker.upper()
        if t in known_words:
            return False
        return rules.resolve_ticker is None or not rules.resolve_ticker(t)

    for f in leaves:
        if _is_ticker_field(f.path) and isinstance(f.value, str) and unknown(f.value):
            reasons.append(f"unknown ticker {f.value} in {f.path}: not in the inputs or the index")
    for f in prose:
        found = [*_TICKER.findall(f.value), *_ONE_LETTER_TICKER.findall(f.value)]
        for t in dict.fromkeys(found):
            if t in NOT_TICKERS or t.replace("-", ".") in NOT_TICKERS:
                continue
            if unknown(t):
                reasons.append(f"unknown ticker {t} in {f.path}: not in the inputs or the index")

    if rules.surface is LlmSurface.RESEARCH:
        quotable: list[str] | None = None  # built only when a verdict phrase turns up
        spans: dict[str, list[tuple[int, int]]] = {}
        for phrase, pattern in _verdict_patterns(rules.verdict_phrases):
            for f in prose:
                hits = list(pattern.finditer(f.value))
                if not hits:
                    continue
                if quotable is None:
                    quotable = _quotable(source_text)
                if f.path not in spans:
                    spans[f.path] = _quote_spans(f, quotable)
                if any(not _quoted(m, f.value, spans[f.path]) for m in hits):
                    reasons.append(
                        f'verdict phrase "{phrase}" in {f.path}: research describes and asks, '
                        "it doesn't judge"
                    )
    return list(dict.fromkeys(reasons))


def numeric_inputs(values: Mapping[str, Any]) -> list[str]:
    """Paths of raw numbers in inputs. The tool surface sends no company numbers at all."""
    return [
        f.path
        for f in walk(values)
        if isinstance(f.value, int | float) and not isinstance(f.value, bool)
    ]
