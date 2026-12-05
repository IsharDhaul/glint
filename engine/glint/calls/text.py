"""Words and lexicon matches: one definition shared by the generator and the stress features.

A word is a run of letters or digits, joined across an inner apostrophe, full stop or hyphen,
or a comma between digits ("don't", "4.2", "12,400", "cold-chain" are one word each). A lexicon
term is one or more words; it matches case-insensitively on whole words, with any whitespace
between its words and either apostrophe (' or ’). Within one lexicon, matches never overlap:
the longest term wins.
"""

import re
from collections.abc import Iterable
from dataclasses import dataclass

WORD_RE = re.compile(r"[A-Za-z0-9]+(?:(?:['’.\-]|(?<=\d),(?=\d))[A-Za-z0-9]+)*")
_TERM_WORD_RE = re.compile(r"[a-z0-9]+(?:['.\-][a-z0-9]+)*")
_LEFT = r"(?<![A-Za-z0-9'’.\-])"
_RIGHT = r"(?![A-Za-z0-9]|['’.\-][A-Za-z0-9])"


def word_count(text: str) -> int:
    return sum(1 for _ in WORD_RE.finditer(text))


def normalize_term(term: str) -> tuple[str, ...]:
    """A lexicon term as lower-case words ("We don’t" → ("we", "don't"))."""
    return tuple(_TERM_WORD_RE.findall(term.lower().replace("’", "'")))


def _term_pattern(words: tuple[str, ...]) -> str:
    return r"\s+".join(re.escape(w).replace("'", "['’]") for w in words)


@dataclass(frozen=True)
class Match:
    start: int
    end: int
    term: str


class Matcher:
    """Finds a lexicon's terms in text."""

    def __init__(self, terms: Iterable[str]) -> None:
        words = sorted(
            {normalize_term(t) for t in terms if normalize_term(t)},
            key=lambda w: (-len(" ".join(w)), w),
        )
        self.terms: tuple[tuple[str, ...], ...] = tuple(words)
        if words:
            alt = "|".join(_term_pattern(w) for w in words)
            self._re: re.Pattern[str] | None = re.compile(
                f"{_LEFT}(?:{alt}){_RIGHT}", re.IGNORECASE
            )
        else:
            self._re = None

    def find(self, text: str) -> list[Match]:
        if self._re is None:
            return []
        return [
            Match(m.start(), m.end(), " ".join(normalize_term(m.group(0))))
            for m in self._re.finditer(text)
        ]

    def count(self, text: str) -> int:
        return len(self.find(text))
