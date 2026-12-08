"""WT-56: ADBE's and Viavi's non-current `LongTermDebt`, and KO's / Fortinet's short-term investments.

The numbers are the filings' own (the balance-sheet pages quoted in config/concepts.yaml), $ as filed.
"""

import copy
from datetime import date
from typing import Any

import pytest
import yaml

from glint.contracts.enums import Basis, LineItem, Taxonomy
from glint.core.errors import ContractError
from glint.financials.concepts import DEFAULT_CONCEPTS_PATH, CikNote, parse_concepts
from glint.financials.facts import Fact
from glint.financials.normalize import normalize_company
from tests.financials.conftest import concepts

END = date(2026, 8, 28)
ADBE, VIAV, KO, OTHER = "0000796343", "0000912093", "0000021344", "0000099999"


def inst(tag: str, val: float, end: date = END, accn: str = "0000796343-26-000156") -> Fact:
    return Fact(
        taxonomy=Taxonomy.US_GAAP, tag=tag, unit="USD", start=None, end=end, val=val, accn=accn,
        fy=2026, fp="Q3", form="10-Q", filed=date(2026, 9, 24),
    )  # fmt: skip


def total_debt(cik: str, *facts: Fact) -> float | None:
    cf = normalize_company(cik, list(facts), concepts())
    v = cf.latest(LineItem.TOTAL_DEBT, Basis.MRQ)
    return None if v is None else v.value


def sti(cik: str, *facts: Fact) -> float | None:
    cf = normalize_company(cik, list(facts), concepts())
    v = cf.latest(LineItem.ST_INVESTMENTS, Basis.MRQ)
    return None if v is None else v.value


ADBE_Q3 = (inst("DebtCurrent", 1_597_000_000), inst("LongTermDebt", 4_766_000_000))


def test_adobe_total_debt_is_both_lines_of_its_balance_sheet() -> None:
    """10-Q 0000796343-26-000156: Debt 1,597 current and Debt 4,766 long-term: 6,363."""
    assert total_debt(ADBE, *ADBE_Q3) == 6_363_000_000


def test_viavi_total_debt_is_both_lines_of_its_balance_sheet() -> None:
    """10-Q 0001628280-26-071076: Short-term debt 245 and Long-term debt 397: 642."""
    q3 = (inst("DebtCurrent", 245_000_000, accn="0001628280-26-071076"),
          inst("LongTermDebt", 397_000_000, accn="0001628280-26-071076"))  # fmt: skip
    assert total_debt(VIAV, *q3) == 642_000_000


def test_everyone_else_keeps_the_rule_that_long_term_debt_includes_the_current_portion() -> None:
    """The scan of 8 Dec 2026: 418 of 537 testable filers use LongTermDebt that way, so the override is
    per company, never a change of the rule."""
    assert total_debt(OTHER, *ADBE_Q3) == 4_766_000_000


def test_the_override_changes_nothing_when_nothing_is_current() -> None:
    """ADBE's 10-K 2025-11-28: Debt current 0, long-term 6,210."""
    fy = date(2025, 11, 28)
    assert (
        total_debt(ADBE, inst("DebtCurrent", 0, fy), inst("LongTermDebt", 6_210_000_000, fy))
        == 6_210_000_000
    )


def test_every_override_names_its_filing_and_who_keyed_it() -> None:
    notes = concepts()[LineItem.DEBT_NONCURRENT].excludes_current
    assert set(notes) >= {ADBE, VIAV}
    for cik, note in notes.items():
        assert isinstance(note, CikNote) and len(cik) == 10
        assert (
            "0001" in note.evidence or "-26-" in note.evidence or "-25-" in note.evidence
        )  # an accession
        assert note.keyed_by


KO_Q3 = date(2026, 10, 2)
KO_FACTS = (
    inst("OtherShortTermInvestments", 231_000_000, KO_Q3, "0001628280-26-067844"),
    inst("MarketableSecurities", 2_910_000_000, KO_Q3, "0001628280-26-067844"),
)


def test_ko_short_term_investments_are_both_current_lines() -> None:
    """10-Q 0001628280-26-067844: Short-term investments 231 and Marketable securities 2,910."""
    assert sti(KO, *KO_FACTS) == 3_141_000_000


def test_marketable_securities_alone_is_never_a_short_term_investment() -> None:
    """The tag says nothing of current or not, so for anyone else it is not read at all."""
    assert sti(OTHER, KO_FACTS[1]) is None


def test_other_short_term_investments_count_where_no_other_tag_is_filed() -> None:
    """Fortinet 10-Q 0001262039-26-000027: Short-term investments 1,048.4, tagged OtherShortTermInvestments."""
    assert (
        sti(OTHER, inst("OtherShortTermInvestments", 1_048_400_000, date(2026, 9, 30)))
        == 1_048_400_000
    )


def test_other_short_term_investments_never_override_the_usual_tags() -> None:
    both = (inst("ShortTermInvestments", 500), inst("OtherShortTermInvestments", 70))
    assert sti(OTHER, *both) == 500


@pytest.mark.parametrize("cik", [ADBE, VIAV, KO])
def test_overrides_are_keyed_with_ten_digit_ciks(cik: str) -> None:
    c = concepts()
    assert (
        cik in c[LineItem.DEBT_NONCURRENT].excludes_current
        or cik in c[LineItem.ST_INVESTMENTS].cik_sums
    )


def test_the_override_is_for_the_long_term_debt_tag_only() -> None:
    """The other `includes_current` tag says in its name that it includes the current maturities, so an
    ADBE period filed with it keeps the rule: no double count (review of WT-56)."""
    including = "LongTermDebtAndCapitalLeaseObligationsIncludingCurrentMaturities"
    facts = (inst("DebtCurrent", 1_000_000_000), inst(including, 5_000_000_000))
    assert total_debt(ADBE, *facts) == 5_000_000_000


def test_adobes_long_term_debt_was_non_current_when_current_debt_was_larger() -> None:
    """2019-05-31 (companyfacts): LongTermDebt 987.9M beside a current 3,145.7M: it cannot include it."""
    d = date(2019, 5, 31)
    facts = (inst("DebtCurrent", 3_145_668_000, d), inst("LongTermDebt", 987_938_000, d))
    assert total_debt(ADBE, *facts) == 4_133_606_000


def test_an_excludes_current_entry_needs_includes_current_and_its_evidence() -> None:
    raw: dict[str, Any] = yaml.safe_load(DEFAULT_CONCEPTS_PATH.read_text())
    no_includes = copy.deepcopy(raw)
    no_includes["line_items"]["debt_noncurrent"]["includes_current"] = []
    with pytest.raises(ContractError, match="excludes_current needs includes_current"):
        parse_concepts(no_includes)
    no_keyer = copy.deepcopy(raw)
    del no_keyer["line_items"]["debt_noncurrent"]["excludes_current"]["0000796343"]["keyed_by"]
    with pytest.raises(ContractError):
        parse_concepts(no_keyer)
