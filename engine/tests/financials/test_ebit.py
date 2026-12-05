"""EBIT fallback: pretax income + interest expense, per company (financials/ebit.py)."""

from datetime import date

import pytest
import yaml

from glint.contracts.enums import Basis, LineItem, Sector, Taxonomy
from glint.core.errors import ContractError
from glint.financials.concepts import DEFAULT_CONCEPTS_PATH, parse_concepts
from glint.financials.ebit import apply_company_fallbacks
from glint.financials.facts import Fact
from glint.financials.normalize import normalize_company
from glint.financials.periods import Period
from glint.financials.select import Value
from tests.financials.conftest import concepts, fixture_facts

D = date.fromisoformat
FY24 = Period(end=D("2024-12-31"), start=D("2024-01-01"))
FY25 = Period(end=D("2025-12-31"), start=D("2025-01-01"))
Q3 = Period(end=D("2025-09-30"), start=D("2025-07-01"))
OI, PT, IE = LineItem.OPERATING_INCOME, LineItem.PRETAX_INCOME, LineItem.INTEREST_EXPENSE


def _v(item: LineItem, value: float, period: Period, tag: str | None = "T") -> Value:
    return Value(
        item=item,
        period=period,
        value=value,
        unit="USD",
        source_tag=tag,
        source_accn=f"a-{item}",
        filed=D("2026-02-01"),
        first_filed_value=value,
        first_filed_date=D("2026-02-01"),
        derived=tag is None,
    )


def _sel(oi: dict[Period, float]) -> dict[LineItem, dict[Period, Value]]:
    return {
        PT: {p: _v(PT, x, p) for p, x in {FY24: 900.0, FY25: 1000.0, Q3: 250.0}.items()},
        IE: {p: _v(IE, x, p) for p, x in {FY24: 40.0, FY25: 50.0, Q3: 12.0}.items()},
        OI: {p: _v(OI, x, p, "OperatingIncomeLoss") for p, x in oi.items()},
    }


def test_no_line_for_the_latest_year_uses_pretax_plus_interest_everywhere() -> None:
    out, notes = apply_company_fallbacks(_sel({FY24: 999.0}), concepts(), Sector.ENERGY)
    oi = out[OI]
    assert {p: v.value for p, v in oi.items()} == {FY24: 940.0, FY25: 1050.0, Q3: 262.0}
    assert all(v.derived and v.source_tag is None for v in oi.values())  # → DERIVED_INPUT
    assert oi[FY25].inputs == ("+ pretax_income (T)", "+ interest_expense (T)")
    assert notes == [
        "operating_income: not filed for the fiscal year to 2025-12-31; "
        "pretax_income + interest_expense used for all 3 periods (1 tagged set aside)"
    ]


def test_a_company_that_files_the_line_keeps_it() -> None:
    sel = _sel({FY25: 1111.0})
    out, notes = apply_company_fallbacks(sel, concepts(), Sector.ENERGY)
    assert out[OI] is sel[OI] and notes == []  # not even other periods are filled


@pytest.mark.parametrize("sector", [Sector.BANKS, Sector.INSURANCE, Sector.CAPITAL_MARKETS])
def test_financial_sectors_never_get_it(sector: Sector) -> None:
    out, notes = apply_company_fallbacks(_sel({}), concepts(), sector)
    assert out[OI] == {} and notes == []


def test_missing_interest_for_the_latest_year_leaves_it_missing() -> None:
    sel = _sel({})
    del sel[IE][FY25]
    out, notes = apply_company_fallbacks(sel, concepts(), Sector.ENERGY)
    assert out[OI] == {} and notes == []  # no zero, no partial series


def test_concept_rules_are_checked() -> None:
    base = {"kind": "duration", "unit": "currency", "tags": {"us-gaap": ["X"]}}
    for bad, error in (
        ({"derive": "pretax_income", "company_fallback": {"derive": "pretax_income", "note": "n"}},
         "can't both be set"),
        ({"company_fallback": {"derive": "operating_income + dna", "note": "n"}},
         "refers to itself"),
        ({"company_fallback": {"derive": "pretax_income + cash", "note": "n"}},
         "mixes durations and instants"),
        ({"company_fallback": {"derive": "pretax_income + fcf", "note": "n"}},
         "is itself derived"),
    ):  # fmt: skip
        raw = yaml.safe_load(DEFAULT_CONCEPTS_PATH.read_text())
        raw["line_items"]["operating_income"] = base | bad
        with pytest.raises(ContractError, match=error):
            parse_concepts(raw)


# XOM's 10-K for 2025 (accn 0000034088-26-000045) and 2024 (0000034088-25-000010), as filed in
# XBRL: income before taxes and interest expense; it files no OperatingIncomeLoss. (The XOM
# fixture is the new holding company's 2026 10-Qs only, with no fiscal year to anchor on.)
_PRETAX = (
    "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest"
)
_XOM = [
    (_PRETAX, FY24, 48_873e6, "0000034088-25-000010", D("2025-02-19")),
    ("InterestExpense", FY24, 996e6, "0000034088-25-000010", D("2025-02-19")),
    (_PRETAX, FY25, 41_268e6, "0000034088-26-000045", D("2026-02-18")),
    ("InterestExpense", FY25, 603e6, "0000034088-26-000045", D("2026-02-18")),
]


def _xom_facts() -> list[Fact]:
    return [
        Fact(
            Taxonomy.US_GAAP, tag, "USD", p.start, p.end, val, accn, p.end.year, "FY", "10-K", filed
        )
        for tag, p, val, accn, filed in _XOM
    ]


def test_xom_end_to_end() -> None:
    cf = normalize_company("0000034088", _xom_facts(), concepts(), sector=Sector.ENERGY)
    fy = cf.series(LineItem.OPERATING_INCOME, Basis.FY)
    assert {d: v.value for d, v in fy.items()} == {
        FY24.end: 48_873e6 + 996e6,  # 49,869
        FY25.end: 41_268e6 + 603e6,  # 41,871
    }
    assert all(v.derived and v.source_accn for v in fy.values())
    assert fy[FY25.end].source_accn == "0000034088-26-000045"
    assert any(
        "operating_income: not filed for the fiscal year to 2025-12-31" in w for w in cf.warnings
    )
    # ebitda reads operating_income: it would follow the fallback (dna isn't in these facts).
    assert cf.series(LineItem.EBITDA, Basis.FY) == {}


def test_realty_income_fixture_stays_missing() -> None:
    """O (fixture) files no operating-income line, and its interest expense stops after 2023,
    so its latest fiscal year can't be derived: no EBIT, rather than a partial series."""
    cf = normalize_company("0000726728", fixture_facts("O"), concepts(), sector=Sector.REAL_ESTATE)
    assert cf.series(LineItem.PRETAX_INCOME, Basis.FY)  # it has pretax income ...
    assert cf.series(LineItem.OPERATING_INCOME, Basis.FY) == {}  # ... but no EBIT
    assert cf.series(LineItem.OPERATING_INCOME, Basis.TTM) == {}


def test_a_fixture_company_with_the_line_is_unchanged() -> None:
    with_sector = normalize_company(
        "0000320193", fixture_facts("AAPL"), concepts(), sector=Sector.TECHNOLOGY
    )
    without = normalize_company("0000320193", fixture_facts("AAPL"), concepts())
    a = with_sector.series(LineItem.OPERATING_INCOME, Basis.TTM)
    assert a and a == without.series(LineItem.OPERATING_INCOME, Basis.TTM)
    assert not any(v.derived for v in a.values())
