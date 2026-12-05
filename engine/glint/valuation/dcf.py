"""A simple DCF and its reverse (WT-25 step 3). Pure: numbers in, numbers out.

Method (the golden spreadsheet's, engine/tests/valuation/fixtures/golden-dcf.xlsx):

- FCF_t = FCF₀ × (1+g)^t for t = 1…N, end of year, discounted at (1+r)^t.
- Terminal value at N = FCF_N × (1+g_T) / (r − g_T) (Gordon growth), discounted at (1+r)^N.
- EV = Σ PV(FCF_t) + PV(TV); equity = EV − net debt; value per share = equity / diluted shares.
- Terminal share = PV(TV) / EV.

Reverse DCF: the growth g that makes the value per share equal the price, with r, g_T and N held.
Value per share rises with g whenever FCF₀ > 0, so bisection finds the one root.
"""

from dataclasses import dataclass

# Search limits for the reverse DCF: mathematical bounds on the root, not choices. Growth of −99%
# a year is all but zero cash flow; +1,000% a year for N years is beyond any price.
SEARCH_LOW = -0.99
SEARCH_HIGH = 10.0
SEARCH_TOLERANCE = 1e-12
MAX_STEPS = 200


@dataclass(frozen=True)
class Dcf:
    pv_explicit: float
    pv_terminal: float
    enterprise_value: float
    equity_value: float
    value_per_share: float
    terminal_share: float


def dcf(
    *,
    fcf0: float,
    net_debt: float,
    shares: float,
    growth: float,
    discount: float,
    terminal: float,
    years: int,
) -> Dcf:
    """The DCF above. Callers check the preconditions first: they're reasons, not errors."""
    if fcf0 <= 0:
        raise ValueError("free cash flow must be positive")
    if shares <= 0:
        raise ValueError("diluted shares must be positive")
    if discount <= terminal:
        raise ValueError("the discount rate must exceed terminal growth")
    if years < 1:
        raise ValueError("at least one explicit year")
    pv_explicit = sum(fcf0 * (1 + growth) ** t / (1 + discount) ** t for t in range(1, years + 1))
    fcf_n = fcf0 * (1 + growth) ** years
    terminal_value = fcf_n * (1 + terminal) / (discount - terminal)
    pv_terminal = terminal_value / (1 + discount) ** years
    ev = pv_explicit + pv_terminal
    equity = ev - net_debt
    return Dcf(
        pv_explicit=pv_explicit,
        pv_terminal=pv_terminal,
        enterprise_value=ev,
        equity_value=equity,
        value_per_share=equity / shares,
        terminal_share=pv_terminal / ev,
    )


def implied_growth(
    *,
    price: float,
    fcf0: float,
    net_debt: float,
    shares: float,
    discount: float,
    terminal: float,
    years: int,
) -> float | None:
    """The growth today's price implies, or None if no growth in the search limits gets there."""

    def gap(g: float) -> float:
        v = dcf(fcf0=fcf0, net_debt=net_debt, shares=shares, growth=g, discount=discount,
                terminal=terminal, years=years)  # fmt: skip
        return v.value_per_share - price

    lo, hi = SEARCH_LOW, SEARCH_HIGH
    f_lo, f_hi = gap(lo), gap(hi)
    if f_lo > 0 or f_hi < 0:
        return None
    for _ in range(MAX_STEPS):
        mid = (lo + hi) / 2
        f_mid = gap(mid)
        if f_mid == 0 or hi - lo < SEARCH_TOLERANCE:
            return mid
        if f_mid < 0:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2
