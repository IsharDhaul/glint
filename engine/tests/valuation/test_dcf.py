"""DCF against the hand-built golden spreadsheet, and the reverse DCF round trip (WT-25 step 3).

`fixtures/golden-dcf.xlsx` holds five cases built by hand before any valuation code, with real
filing inputs cited by tag, period and accession, and every calculation a spreadsheet formula.
`golden-dcf.csv` is that workbook's evaluated Summary sheet (decisions/WT-25.md says how it was
evaluated). The acceptance box: the code matches it within 0.1%.
"""

import csv
import random
from pathlib import Path

import pytest

from glint.valuation.dcf import Dcf, dcf, implied_growth

GOLDEN = Path(__file__).parent / "fixtures" / "golden-dcf.csv"
ACCEPTANCE = 1e-3  # 0.1%


def _cases() -> list[dict[str, str]]:
    with GOLDEN.open() as fh:
        return list(csv.DictReader(fh))


CASES = _cases()


def _run(c: dict[str, str], growth: float | None = None) -> Dcf:
    return dcf(
        fcf0=float(c["fcf_ttm"]),
        net_debt=float(c["net_debt"]),
        shares=float(c["diluted_shares"]),
        growth=float(c["growth"]) if growth is None else growth,
        discount=float(c["discount_rate"]),
        terminal=float(c["terminal_growth"]),
        years=int(c["years"]),
    )


def test_there_are_five_golden_cases() -> None:
    assert [c["case"] for c in CASES] == ["ADBE", "AAPL", "JNJ", "HD", "CSCO"]


@pytest.mark.parametrize("case", CASES, ids=[c["case"] for c in CASES])
def test_golden_dcf_matches_the_spreadsheet(case: dict[str, str]) -> None:
    got = _run(case)
    for field in (
        "pv_explicit", "pv_terminal", "enterprise_value", "equity_value", "value_per_share",
        "terminal_share",
    ):  # fmt: skip
        want = float(case[field])
        assert getattr(got, field) == pytest.approx(want, rel=ACCEPTANCE), field
        # The same formula, so far tighter than the acceptance box in practice.
        assert getattr(got, field) == pytest.approx(want, rel=1e-9), field


@pytest.mark.parametrize("case", CASES, ids=[c["case"] for c in CASES])
def test_reverse_dcf_round_trips_to_today_price(case: dict[str, str]) -> None:
    price = float(case["price"])
    g = implied_growth(
        price=price,
        fcf0=float(case["fcf_ttm"]),
        net_debt=float(case["net_debt"]),
        shares=float(case["diluted_shares"]),
        discount=float(case["discount_rate"]),
        terminal=float(case["terminal_growth"]),
        years=int(case["years"]),
    )
    assert g is not None
    back = _run(case, growth=g)
    assert back.value_per_share == pytest.approx(price, rel=ACCEPTANCE)
    assert back.value_per_share == pytest.approx(price, rel=1e-9)


def _random_value(*args: float) -> float:
    fcf0, net_debt, shares, growth, r, gt, years = args
    return dcf(fcf0=fcf0, net_debt=net_debt, shares=shares, growth=growth, discount=r,
               terminal=gt, years=int(years)).value_per_share  # fmt: skip


def test_reverse_dcf_round_trips_on_random_inputs() -> None:
    rnd = random.Random(25)
    checked = 0
    for _ in range(500):
        fcf0 = rnd.uniform(1e6, 1e11)
        shares = rnd.uniform(1e6, 1e10)
        net_debt = rnd.uniform(-0.5, 2.0) * fcf0 * 5
        r = rnd.uniform(0.05, 0.15)
        gt = rnd.uniform(0.0, min(0.04, r - 0.02))
        years = rnd.randint(1, 10)
        g = rnd.uniform(-0.1, 0.25)

        price = _random_value(fcf0, net_debt, shares, g, r, gt, years)
        if price <= 0:
            continue
        found = implied_growth(price=price, fcf0=fcf0, net_debt=net_debt, shares=shares,
                               discount=r, terminal=gt, years=years)  # fmt: skip
        assert found is not None and found == pytest.approx(g, abs=1e-9)
        back = _random_value(fcf0, net_debt, shares, found, r, gt, years)
        assert back == pytest.approx(price, rel=1e-9)
        checked += 1
    assert checked > 300


def _implied(price: float) -> float | None:
    return implied_growth(price=price, fcf0=1e9, net_debt=0.0, shares=1e8, discount=0.09,
                          terminal=0.03, years=10)  # fmt: skip


def test_reverse_dcf_says_none_when_no_growth_reaches_the_price() -> None:
    assert _implied(1e15) is None
    assert _implied(0.0) is None, "even −99% a year leaves some value"


def _value(growth: float, discount: float) -> float:
    return dcf(fcf0=1e9, net_debt=5e9, shares=1e8, growth=growth, discount=discount,
               terminal=0.025, years=10).value_per_share  # fmt: skip


def test_value_per_share_rises_with_growth_and_falls_with_discount() -> None:
    assert _value(0.02, 0.09) < _value(0.08, 0.09)
    assert _value(0.08, 0.11) < _value(0.08, 0.09)


@pytest.mark.parametrize(
    ("fcf0", "shares", "terminal", "years", "message"),
    [(-1.0, 1e8, 0.03, 10, "free cash flow"), (0.0, 1e8, 0.03, 10, "free cash flow"),
     (1e9, 0.0, 0.03, 10, "shares"), (1e9, 1e8, 0.09, 10, "discount rate"),
     (1e9, 1e8, 0.03, 0, "year")],
)  # fmt: skip
def test_preconditions_are_checked(
    fcf0: float, shares: float, terminal: float, years: int, message: str
) -> None:
    with pytest.raises(ValueError, match=message):
        dcf(fcf0=fcf0, net_debt=0.0, shares=shares, growth=0.05, discount=0.09,
            terminal=terminal, years=years)  # fmt: skip
