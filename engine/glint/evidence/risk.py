"""Risk-factor headings added or removed against the previous 10-K (WT-65 step 4). Pure; no model.

The headings come from WT-24's extractor (`FilingText.risk_headings`, verbatim with offsets). Two
headings are the same when their text is the same after collapsing runs of whitespace (a heading
printed over two lines in one year and one line the next is not a change). Nothing else is
normalised: a reworded heading is one heading removed and one added, which is what a reader
comparing the two lists would see.

A heading that appears more than once is matched by count: if the new 10-K has it twice and the
old one once, one is added.
"""

import re
from collections import Counter
from dataclasses import dataclass

from glint.filingtext.models import FilingText, RiskHeading

_SPACES = re.compile(r"\s+")


def heading_key(text: str) -> str:
    return _SPACES.sub(" ", text).strip()


@dataclass(frozen=True)
class HeadingDiff:
    added: list[RiskHeading]  # in the new filing, in its order
    removed: list[RiskHeading]  # in the old filing, in its order


def diff_headings(new: FilingText, old: FilingText) -> HeadingDiff:
    return HeadingDiff(
        added=_missing_from(new.risk_headings, old.risk_headings),
        removed=_missing_from(old.risk_headings, new.risk_headings),
    )


def _missing_from(these: list[RiskHeading], other: list[RiskHeading]) -> list[RiskHeading]:
    """Headings of `these` with no counterpart in `other`, matched by text and count."""
    left = Counter(heading_key(h.excerpt.text) for h in other)
    out: list[RiskHeading] = []
    for h in these:
        k = heading_key(h.excerpt.text)
        if left[k] > 0:
            left[k] -= 1
        else:
            out.append(h)
    return out
