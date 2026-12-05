"""DCF assumptions, the n/m rules, and the full DCF response (WT-25 steps 3–4).

Assumptions are choices (principle 10): a person or an agent sets them inside the ranges in
`config/valuation.yaml`, and the response says who set them. Every number is computed here from
the build's inputs, never supplied.
"""

import math
from dataclasses import dataclass

import duckdb

from glint.contracts.api import CellNote
from glint.contracts.config import DcfConfig, Range
from glint.contracts.enums import AssumptionSetter, NoteCode
from glint.contracts.valuation import DcfAssumptions, DcfResponse, DcfResult
from glint.valuation.dcf import dcf, implied_growth
from glint.valuation.inputs import EV_NOT_MEANINGFUL, Inputs, read_inputs


class AssumptionError(ValueError):
    """Assumptions outside the configured ranges. `problems` reads as sentences for the UI."""

    def __init__(self, problems: list[str]) -> None:
        super().__init__("; ".join(problems))
        self.problems = problems


@dataclass(frozen=True)
class _Field:
    name: str
    label: str
    rng: Range


def _pct(x: float) -> str:
    return f"{x * 100:g}%"


def defaults(cfg: DcfConfig) -> DcfAssumptions:
    """The configured defaults, set_by DEFAULT."""
    values = (cfg.growth.default, cfg.discount_rate.default, cfg.terminal_growth.default)
    if any(v is None for v in values) or cfg.explicit_years is None:
        raise ValueError("config/valuation.yaml: a DCF default is not set")
    g, r, t = (float(v) for v in values if v is not None)
    return DcfAssumptions(growth=g, discount_rate=r, terminal_growth=t, years=cfg.explicit_years)


def resolve(a: DcfAssumptions, cfg: DcfConfig) -> DcfAssumptions:
    """`a` with its years filled from config, after checking every value against its range."""
    problems = [
        f"{label} must be a finite number"
        for label, v in (("Growth", a.growth), ("Discount rate", a.discount_rate),
                         ("Terminal growth", a.terminal_growth))
        if not math.isfinite(v)
    ]  # fmt: skip
    if problems:  # NaN passes every comparison below, so stop here
        raise AssumptionError(problems)
    for f in (
        _Field("growth", "Growth", cfg.growth),
        _Field("discount_rate", "Discount rate", cfg.discount_rate),
        _Field("terminal_growth", "Terminal growth", cfg.terminal_growth),
    ):
        v: float = getattr(a, f.name)
        lo, hi = f.rng.min, f.rng.max
        if (lo is not None and v < lo) or (hi is not None and v > hi):
            problems.append(
                f"{f.label} {_pct(v)} is outside the allowed range "
                f"{_pct(lo if lo is not None else v)} to {_pct(hi if hi is not None else v)}"
            )
    gap = cfg.min_discount_minus_terminal
    if gap is not None and a.discount_rate - a.terminal_growth < gap - 1e-12:
        problems.append(
            f"The discount rate ({_pct(a.discount_rate)}) must exceed terminal growth "
            f"({_pct(a.terminal_growth)}) by at least {_pct(gap)}"
        )
    most = cfg.explicit_years
    years = a.years if a.years is not None else most
    if years is None or years < 1 or (most is not None and years > most):
        problems.append(f"Explicit years must be between 1 and {most}")
    if problems:
        raise AssumptionError(problems)
    return a.model_copy(update={"years": years})


def _usd(x: float) -> str:
    sign = "−" if x < 0 else ""
    for size, suffix in ((1e12, "T"), (1e9, "B"), (1e6, "M")):
        if abs(x) >= size:
            return f"{sign}${abs(x) / size:,.1f}{suffix}"
    return f"{sign}${abs(x):,.0f}"


def result(i: Inputs, a: DcfAssumptions) -> DcfResult:
    """Value per share, terminal share and the implied growth, or n/m with the reason."""
    years = a.years
    assert years is not None, "resolve() fills years"
    fcf, nd, shares = i.fcf_ttm, i.net_debt, i.diluted_shares
    sector_or_basis = i.blocker is not None and i.blocker.code in EV_NOT_MEANINGFUL
    if not sector_or_basis and fcf is not None and fcf <= 0:
        # Before any other missing input: no inputs would make this DCF meaningful.
        return DcfResult(
            value_per_share=None, terminal_share=None, implied_growth=None,
            note=CellNote(
                code=NoteCode.NEGATIVE_DENOMINATOR,
                message=f"Free cash flow (TTM) is {_usd(fcf)}: growing a negative or zero cash "
                "flow doesn't value the business, so the DCF is not meaningful",
            ),
        )  # fmt: skip
    if i.blocker is not None:
        return DcfResult(value_per_share=None, terminal_share=None, implied_growth=None,
                         note=i.blocker)  # fmt: skip
    assert fcf is not None and nd is not None and shares is not None, "else a blocker"
    if shares <= 0:
        return DcfResult(
            value_per_share=None, terminal_share=None, implied_growth=None,
            note=CellNote(code=NoteCode.NEGATIVE_DENOMINATOR,
                          message=f"diluted_shares is {shares:,.0f} as filed: no per-share value"),
        )  # fmt: skip
    kw = {"fcf0": fcf, "net_debt": nd, "shares": shares, "discount": a.discount_rate,
          "terminal": a.terminal_growth}  # fmt: skip
    d = dcf(growth=a.growth, years=years, **kw)
    implied = None
    if i.price is not None and i.price > 0:
        implied = implied_growth(price=i.price, years=years, **kw)
    note: CellNote | None = None
    value: float | None = d.value_per_share
    if d.equity_value <= 0:
        value = None
        note = CellNote(
            code=NoteCode.NEGATIVE_DENOMINATOR,
            message=f"Net debt ({_usd(nd)}) exceeds the DCF's enterprise value "
            f"({_usd(d.enterprise_value)}): no value is left per share, so it's not meaningful",
        )
    if value is not None:
        # The one note qualifies the value first (an input that leaves something out); a missing
        # implied growth is named as such, so it never reads as a missing value.
        why_no_implied = None
        if i.price is None:
            price_note = i.notes.get("price")
            why_no_implied = price_note.message if price_note else "no close in this build"
        elif i.price <= 0:
            why_no_implied = f"the close ({i.price}) is not positive"
        elif implied is None:
            why_no_implied = "no growth between −99% and +1,000% a year gives today's price"
        excludes = [f"{name}: {n.message}" for name, n in i.notes.items()
                    if n.code is NoteCode.INPUT_EXCLUDES]  # fmt: skip
        parts = excludes + ([f"implied_growth: {why_no_implied}"] if why_no_implied else [])
        if parts:
            code = NoteCode.INPUT_EXCLUDES if excludes else NoteCode.MISSING_INPUT
            note = CellNote(code=code, message="; ".join(parts))
    return DcfResult(value_per_share=value, terminal_share=d.terminal_share,
                     implied_growth=implied, note=note)  # fmt: skip


def build_dcf(
    cur: duckdb.DuckDBPyConnection,
    cik: str,
    *,
    assumptions: DcfAssumptions,
    set_by: AssumptionSetter,
    cfg: DcfConfig,
    build_id: str | None,
) -> DcfResponse:
    """The DCF for one company on the build: assumptions (checked), who set them, the result and
    every input with its source. Raises AssumptionError outside the configured ranges."""
    a = resolve(assumptions, cfg)
    if set_by is AssumptionSetter.DEFAULT and a != defaults(cfg):
        raise AssumptionError(
            ["set_by 'default' means the configured defaults; these assumptions differ, so they "
             "are a choice: send set_by 'person' or 'agent'"]
        )  # fmt: skip
    i = read_inputs(cur, cik)
    return DcfResponse(
        build_id=build_id, ticker=i.company.ticker, assumptions=a, set_by=set_by,
        result=result(i, a), inputs=i.listed,
    )  # fmt: skip
