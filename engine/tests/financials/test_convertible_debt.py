"""Convertible notes count as debt only where they are the filer's only tagged debt
(config/concepts.yaml debt_current / debt_noncurrent fallbacks)."""

from datetime import date

from glint.contracts.enums import Basis, LineItem, Taxonomy
from glint.financials.facts import Fact
from glint.financials.normalize import normalize_company
from tests.financials.conftest import concepts

AT = date(2026, 6, 30)
ACCN = "0000000001-26-000010"


def fact(tag: str, val: float) -> Fact:
    return Fact(
        Taxonomy.US_GAAP, tag, "USD", None, AT, val, ACCN, 2026, "Q2", "10-Q", date(2026, 8, 5)
    )


def debt(facts: list[Fact]) -> float | None:
    out = normalize_company("0000000001", facts, concepts())
    v = out.series(LineItem.TOTAL_DEBT, Basis.MRQ).get(AT)
    return None if v is None else v.value


def test_convertible_only_filer() -> None:
    """PANW-like: convertible notes current + non-current are the whole debt."""
    assert (
        debt([fact("ConvertibleDebtCurrent", 120), fact("ConvertibleDebtNoncurrent", 880)]) == 1_000
    )


def test_convertible_noncurrent_alone() -> None:
    """DDOG-like: no current portion means nothing due within a year."""
    assert debt([fact("ConvertibleLongTermNotesPayable", 950)]) == 950


def test_a_long_term_debt_tag_wins() -> None:
    """A filed long-term debt line already includes convertibles: never added on top."""
    assert (
        debt([fact("LongTermDebtNoncurrent", 2_000), fact("ConvertibleDebtNoncurrent", 880)])
        == 2_000
    )


def test_current_convertibles_add_to_short_term_borrowings() -> None:
    facts = [
        fact("ShortTermBorrowings", 50),
        fact("ConvertibleDebtCurrent", 120),
        fact("ConvertibleDebtNoncurrent", 880),
    ]
    assert debt(facts) == 1_050


def test_current_ltd_wins_over_current_convertibles() -> None:
    facts = [
        fact("LongTermDebtCurrent", 300),
        fact("ConvertibleDebtCurrent", 120),
        fact("LongTermDebtNoncurrent", 2_000),
    ]
    assert debt(facts) == 2_300
