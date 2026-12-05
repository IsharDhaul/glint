"""Stress features that need no model (WT-28 step 4). Pure functions over a transcript.

Definitions (also in docs/decisions/WT-28.md):

- **Words** are management's words only (participants on the management side), counted per
  section with `calls.text.word_count`. Analysts and the operator are not measured.
- **`<lexicon>` rate** = lexicon hits in management's words in the section × 1,000 / those words,
  for each lexicon in `config/lexicons/`: hedging, uncertainty, positive, negative, deflection.
- **`tone_net` rate** = positive rate − negative rate (per 1,000 words).
- **`<feature>_qa_minus_prepared`** = the Q&A rate minus the prepared-remarks rate. Section null.
- **Percentile** = where this call's value sits among the same company's *earlier* calls (by
  quarter): (earlier values below + ½ × equal) / earlier calls, from 0 to 1. Fewer earlier calls
  than `min_history_calls` (config, 4) gives null with INSUFFICIENT_HISTORY.
- A section with no management words gives a null rate with MISSING_INPUT; a difference with a
  null side is null with the same note.

Which features are on is `features:` in `config/stress.yaml`.
"""

import hashlib
from collections.abc import Sequence
from dataclasses import dataclass, field

from glint.calls.model import quarter_key, sides
from glint.calls.text import Matcher, word_count
from glint.contracts.api import CellNote
from glint.contracts.calls import Call, EvidenceSpan, StressFeature
from glint.contracts.config import Lexicon, StressConfig
from glint.contracts.enums import CallSection, NoteCode, ParticipantSide

DETECTOR_NAME = "glint-stress/1"  # bump on any change to the rules in this module
SECTIONS = (CallSection.PREPARED, CallSection.QA)
TONE_NET = "tone_net"
DIFF_SUFFIX = "_qa_minus_prepared"


class StressConfigError(ValueError):
    pass


def known_features(lexicons: dict[str, Lexicon]) -> list[str]:
    """Every feature this detector can compute: one per lexicon, plus tone_net."""
    names = sorted(lexicons)
    if {"positive", "negative"} <= set(names):
        names.append(TONE_NET)
    return names


@dataclass(frozen=True)
class Detector:
    """Lexicons and config, checked once. `version` names the rules and the exact word lists."""

    config: StressConfig
    lexicons: dict[str, Lexicon]
    matchers: dict[str, Matcher] = field(init=False)
    features: tuple[str, ...] = field(init=False)
    version: str = field(init=False)

    def __post_init__(self) -> None:
        known = known_features(self.lexicons)
        unknown = sorted(set(self.config.features) - set(known))
        if unknown:
            raise StressConfigError(f"config/stress.yaml names unknown features: {unknown}")
        on = tuple(f for f in known if self.config.features.get(f, False))
        h = hashlib.sha256()
        for name in sorted(self.lexicons):
            lex = self.lexicons[name]
            h.update(f"{name}\0{lex.version}\0{'|'.join(sorted(lex.words))}\n".encode())
        object.__setattr__(
            self, "matchers", {n: Matcher(lx.words) for n, lx in self.lexicons.items()}
        )
        object.__setattr__(self, "features", on)
        object.__setattr__(self, "version", f"{DETECTOR_NAME}+lexicons.{h.hexdigest()[:12]}")


@dataclass(frozen=True)
class Measures:
    """Raw counts for one call: management words and lexicon hits per section, and the hits."""

    words: dict[CallSection, int]
    hits: dict[str, dict[CallSection, int]]
    evidence: list[EvidenceSpan]


def measure(call: Call, matchers: dict[str, Matcher]) -> Measures:
    side = sides(call)
    words = dict.fromkeys(SECTIONS, 0)
    hits = {name: dict.fromkeys(SECTIONS, 0) for name in matchers}
    evidence: list[EvidenceSpan] = []
    for seg in call.segments:
        if side[seg.speaker] is not ParticipantSide.MANAGEMENT:
            continue
        words[seg.section] += word_count(seg.text)
        for name in sorted(matchers):
            for m in matchers[name].find(seg.text):
                hits[name][seg.section] += 1
                evidence.append(
                    EvidenceSpan(
                        segment_order=seg.order,
                        start=m.start,
                        end=m.end,
                        text=seg.text[m.start : m.end],
                        feature=name,
                    )
                )
    evidence.sort(key=lambda e: (e.segment_order, e.start, e.feature))
    return Measures(words=words, hits=hits, evidence=evidence)


Key = tuple[str, CallSection | None]
"""(feature name, section); section None for a Q&A-minus-prepared difference."""


@dataclass(frozen=True)
class Value:
    rate: float | None
    note: CellNote | None = None


def _no_words(section: CallSection) -> CellNote:
    where = "prepared remarks" if section is CallSection.PREPARED else "Q&A"
    return CellNote(code=NoteCode.MISSING_INPUT, message=f"No management words in {where}")


def values(m: Measures, features: Sequence[str]) -> dict[Key, Value]:
    """Every enabled feature's value: per section, then Q&A minus prepared."""
    out: dict[Key, Value] = {}

    def rate(lex: str, sec: CallSection) -> float | None:
        w = m.words[sec]
        return m.hits[lex][sec] * 1000 / w if w else None

    for f in features:
        for sec in SECTIONS:
            if f == TONE_NET:
                pos, neg = rate("positive", sec), rate("negative", sec)
                r = None if pos is None or neg is None else pos - neg
            else:
                r = rate(f, sec)
            out[(f, sec)] = Value(r, None if r is not None else _no_words(sec))
        qa, prep = out[(f, CallSection.QA)], out[(f, CallSection.PREPARED)]
        if qa.rate is None or prep.rate is None:
            out[(f + DIFF_SUFFIX, None)] = Value(None, qa.note or prep.note)
        else:
            out[(f + DIFF_SUFFIX, None)] = Value(qa.rate - prep.rate)
    return out


def percentile(x: float, earlier: Sequence[float]) -> float:
    """Mid-rank percentile of `x` among `earlier`, 0–1. `earlier` must not be empty."""
    below = sum(1 for e in earlier if e < x)
    equal = sum(1 for e in earlier if e == x)
    return (below + 0.5 * equal) / len(earlier)


def earlier_calls(call: Call, company_calls: Sequence[Call]) -> list[Call]:
    """The same company's calls from quarters before this one, oldest first."""
    key = quarter_key(call.quarter)
    same = [c for c in company_calls if c.company_id == call.company_id]
    return sorted(
        (c for c in same if quarter_key(c.quarter) < key), key=lambda c: quarter_key(c.quarter)
    )


def _short_history(n: int, need: int) -> CellNote:
    calls = "call" if n == 1 else "calls"
    return CellNote(
        code=NoteCode.INSUFFICIENT_HISTORY,
        message=f"Not enough history: {n} earlier {calls}, {need} needed",
    )


def features_for(
    call: Call, company_calls: Sequence[Call], detector: Detector
) -> tuple[list[StressFeature], Measures, int]:
    """The call's features, each with its percentile against the company's earlier calls."""
    this = measure(call, detector.matchers)
    vals = values(this, detector.features)
    history = earlier_calls(call, company_calls)
    past = [values(measure(c, detector.matchers), detector.features) for c in history]
    need = detector.config.min_history_calls
    out: list[StressFeature] = []
    for (name, sec), v in vals.items():
        pct: float | None = None
        note = v.note
        if v.rate is not None:
            usable = [r for p in past if (r := p[(name, sec)].rate) is not None]
            if len(usable) >= need:
                pct = percentile(v.rate, usable)
            else:
                note = _short_history(len(usable), need)
        out.append(
            StressFeature(name=name, section=sec, rate_per_1000=v.rate, percentile=pct, note=note)
        )
    return out, this, len(history)
