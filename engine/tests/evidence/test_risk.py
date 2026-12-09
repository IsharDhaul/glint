"""Risk-factor headings added or removed against the previous 10-K (WT-65 step 4)."""

from typing import Any

from glint.evidence.risk import diff_headings, heading_key
from glint.filingtext.models import Excerpt, FilingText, RiskHeading


def _heading(text: str, start: int = 0) -> RiskHeading:
    ex = Excerpt(
        accession="a", document="d.htm", section="1A", start=start, end=start + len(text), text=text
    )
    return RiskHeading(excerpt=ex, level=2)


def _ft(headings: list[str]) -> Any:
    class _F:  # only `risk_headings` is read
        def __init__(self) -> None:
            self.risk_headings = [_heading(h, i * 100) for i, h in enumerate(headings)]

    f: FilingText = _F()  # type: ignore[assignment]
    return f


def test_whitespace_is_not_a_change_rewording_is() -> None:
    old = _ft(["Supply  risk\nis high.", "Laws change.", "Same.", "Same."])
    new = _ft(["Supply risk is high.", "Laws and rules change.", "Same.", "Same.", "Same."])
    d = diff_headings(new, old)
    assert [h.excerpt.text for h in d.added] == ["Laws and rules change.", "Same."]
    assert [h.excerpt.text for h in d.removed] == ["Laws change."]
    assert heading_key(" a \t b\n") == "a b"
