"""Grounding: is a model's answer built only from what it was given? (principle 10, PLAN.md §4.5)

Pure functions. The gateway runs `check` on every parsed answer; any reason it returns sends the
answer back once with the reasons, and a second failure shows the plain view instead.

The checks, over every string in the answer ("prose") and the answer's own fields:

1. **Numbers.** Every figure in the prose must appear in the text the model was given (inputs and
   context, exactly as rendered into the prompt) or be the value of one of the answer's own number
   fields (a conviction, a size: choices the caller labels as choices). Figures compare by their
   digits, ignoring sign, grouping and trailing zeros: "−3.1%" in the inputs allows "fell 3.1%",
   but "$1.2B" doesn't match "$1.24B" — the model may not round. Callers give the model figures
   already formatted by `glint.llm.format`, so the prose can quote the page character for
   character. ISO dates must appear whole. Numbers glued to letters ("Q3", "FY2025", "10-K", "1st")
   are labels, not figures, and aren't checked.
2. **Tickers.** Every all-caps token of 2–5 letters in the prose (optionally with a class, "BRK.B")
   that isn't a word in the inputs and isn't a common acronym (`NOT_TICKERS`) must resolve through
   the search index. Fields named `ticker` or `…_tickers` are always checked. Without an index,
   such a token is rejected: it can't be shown to exist.
3. **Verdicts.** On the research surface, none of the configured verdict phrases may appear
   (principle 5: research asks questions; the fund makes calls).
"""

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
# token here is never looked up. (Single letters are never treated as tickers.)
NOT_TICKERS = frozenset(
    """
    AI API ARPU ASC BPS CAGR CAPEX CEO CFO COO CTO CIK COGS CPI DCF EBIT EBITDA EBITDAR EDGAR EPS
    ESG ETF EU EV FCF FDA FIFO FTC FX FY FYE GAAP GDP GMV HQ IFRS IPO IR IRR IT LIFO LLC LP LTM MD
    MRQ NAV NII NIM NM NOI NOPAT NYSE NASDAQ OCF OEM OK OTC PE PP PPE QOQ RD ROA ROE ROIC ROI RPO
    SAAS SBC SEC SGA SIC SKU SPAC TAM TTM UK UN US USA USD VAT VC VIE WACC YOY YTD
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
_UNIT_AFTER = re.compile(r"(?:[KMBT]|x|bn|mn|tn|m|k|b|pp|pts|d)(?![A-Za-z])")
_ORDINAL_AFTER = re.compile(r"(?:st|nd|rd|th)(?![A-Za-z])")
_TICKER = re.compile(r"(?<![A-Za-z0-9$.])\$?([A-Z]{2,5}(?:[.\-][A-Z])?)(?![A-Za-z0-9])")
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


def _glued_to_label(text: str, end: int) -> bool:
    """A number followed directly by letters that aren't a unit: "1A", "2Q", "3rd", "5yr"."""
    if end >= len(text) or not text[end].isalpha():
        return False
    if _ORDINAL_AFTER.match(text, end):
        return True
    return _UNIT_AFTER.match(text, end) is None


def figures(text: str) -> list[str]:
    """The figure tokens in a text: ISO dates whole, then numbers that aren't labels."""
    found = _ISO_DATE.findall(text)
    rest = _FORM_LABEL.sub(" ", _ISO_DATE.sub(" ", text))
    for m in _NUMBER.finditer(rest):
        if _glued_to_label(rest, m.end()):
            continue
        found.append(m.group(1))
    return found


def allowed_figures(source_text: str, numbers: list[float]) -> tuple[set[Decimal], set[str]]:
    values: set[Decimal] = set()
    dates: set[str] = set()
    for tok in figures(source_text):
        if _ISO_DATE.fullmatch(tok):
            dates.add(tok)
            # A year, month or day the inputs contain is allowed on its own ("in 2025").
            for part in tok.split("-"):
                if (c := _canon(part)) is not None:
                    values.add(c)
        elif (c := _canon(tok)) is not None:
            values.add(c)
    for n in numbers:
        if (c := _canon(repr(float(n)))) is not None:
            values.add(c)
            if float(n).is_integer() and (ci := _canon(str(int(n)))) is not None:
                values.add(ci)
    return values, dates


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

    values, dates = allowed_figures(source_text, numbers)
    for f in prose:
        for tok in figures(f.value):
            if _ISO_DATE.fullmatch(tok):
                if tok not in dates:
                    reasons.append(f"invented date {tok} in {f.path}: not in the inputs")
            elif _canon(tok) not in values:
                reasons.append(
                    f"invented number {tok} in {f.path}: not in the inputs or the answer's "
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
        for t in dict.fromkeys(_TICKER.findall(f.value)):
            if t in NOT_TICKERS or t.replace("-", ".") in NOT_TICKERS:
                continue
            if unknown(t):
                reasons.append(f"unknown ticker {t} in {f.path}: not in the inputs or the index")

    if rules.surface is LlmSurface.RESEARCH:
        for phrase, pattern in _verdict_patterns(rules.verdict_phrases):
            for f in prose:
                if pattern.search(f.value):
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
