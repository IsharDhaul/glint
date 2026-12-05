"""Assumption ranges, defaults and the n/m rules (WT-25 step 4)."""

import csv
from datetime import date
from pathlib import Path
from typing import Any

import duckdb
import pytest
import yaml

from glint.contracts.api import CellNote
from glint.contracts.config import CONFIG_DIR, load_valuation
from glint.contracts.enums import AssumptionSetter, NoteCode
from glint.contracts.valuation import DcfAssumptions
from glint.valuation.dcf import dcf
from glint.valuation.inputs import Company, Inputs
from glint.valuation.service import AssumptionError, build_dcf, defaults, resolve, result
from tests.valuation.conftest import fin_row, priced_company

CFG = load_valuation().dcf
GOLDEN = Path(__file__).parent / "fixtures" / "golden-dcf.csv"
CO = Company(cik="1", ticker="T", name="T", display_name="T", sector="Technology", sic=7372,
             kind="operating", is_up_c=False)  # fmt: skip


def _nulls(node: Any, path: str = "") -> list[str]:
    if node is None:
        return [path]
    if isinstance(node, dict):
        return [p for k, v in node.items() for p in _nulls(v, f"{path}.{k}")]  # pyright: ignore[reportUnknownVariableType, reportUnknownArgumentType]
    return []


def test_every_config_value_is_set() -> None:
    raw = yaml.safe_load((CONFIG_DIR / "valuation.yaml").read_text())
    assert _nulls(raw) == []
    d = defaults(CFG)
    assert (d.growth, d.discount_rate, d.terminal_growth, d.years) == (0.05, 0.09, 0.025, 10)
    resolve(d, CFG)  # the defaults pass their own ranges


def test_golden_cases_and_the_demo_sit_inside_the_ranges() -> None:
    with GOLDEN.open() as fh:
        for c in csv.DictReader(fh):
            a = DcfAssumptions(growth=float(c["growth"]), discount_rate=float(c["discount_rate"]),
                               terminal_growth=float(c["terminal_growth"]), years=int(c["years"]))  # fmt: skip
            assert resolve(a, CFG) == a
    demo = resolve(DcfAssumptions(growth=0.08, discount_rate=0.09, terminal_growth=0.03), CFG)
    assert demo.years == 10, "years come from config when not given"


@pytest.mark.parametrize(
    ("a", "says"),
    [
        (DcfAssumptions(growth=0.30, discount_rate=0.09, terminal_growth=0.03), "Growth 30% is outside the allowed range -10% to 25%"),
        (DcfAssumptions(growth=0.05, discount_rate=0.04, terminal_growth=0.01), "Discount rate 4%"),
        (DcfAssumptions(growth=0.05, discount_rate=0.09, terminal_growth=0.05), "Terminal growth 5%"),
        (DcfAssumptions(growth=0.05, discount_rate=0.05, terminal_growth=0.04), "must exceed terminal growth (4%) by at least 2%"),
        (DcfAssumptions(growth=0.05, discount_rate=0.09, terminal_growth=0.03, years=11), "between 1 and 10"),
        (DcfAssumptions(growth=0.05, discount_rate=0.09, terminal_growth=0.03, years=0), "between 1 and 10"),
    ],
)  # fmt: skip
def test_assumptions_outside_the_ranges_are_refused_in_words(a: DcfAssumptions, says: str) -> None:
    with pytest.raises(AssumptionError) as err:
        resolve(a, CFG)
    assert any(says in p for p in err.value.problems), err.value.problems


def _inputs(**kw: Any) -> Inputs:
    base: dict[str, Any] = {"company": CO, "fcf_ttm": 1e9, "net_debt": 2e9, "diluted_shares": 1e8,
                            "price": 120.0, "price_date": date(2026, 12, 3), "listed": []}  # fmt: skip
    base.update(kw)
    return Inputs(**base)


A = DcfAssumptions(growth=0.05, discount_rate=0.09, terminal_growth=0.025, years=10)


def test_a_dcf_with_every_input() -> None:
    r = result(_inputs(), A)
    want = dcf(
        fcf0=1e9, net_debt=2e9, shares=1e8, growth=0.05, discount=0.09, terminal=0.025, years=10
    )
    assert r.value_per_share == want.value_per_share and r.terminal_share == want.terminal_share
    assert r.implied_growth is not None and r.note is None


@pytest.mark.parametrize("fcf", [-5e8, 0.0])
def test_negative_free_cash_flow_is_not_meaningful(fcf: float) -> None:
    missing_debt = CellNote(code=NoteCode.MISSING_INPUT, message="total_debt_mrq: nothing")
    r = result(_inputs(fcf_ttm=fcf, net_debt=None, blocker=missing_debt), A)
    assert r.value_per_share is None and r.implied_growth is None and r.terminal_share is None
    assert r.note is not None and r.note.code is NoteCode.NEGATIVE_DENOMINATOR
    assert "Free cash flow (TTM)" in r.note.message, "the n/m reason wins over a missing input"


def test_sector_comes_before_cash_flow() -> None:
    bank = CellNote(code=NoteCode.NOT_APPLICABLE_SECTOR, message="not meaningful for banks")
    r = result(_inputs(fcf_ttm=-1.0, blocker=bank), A)
    assert r.note == bank and r.value_per_share is None


def test_net_debt_above_the_enterprise_value_is_not_meaningful() -> None:
    r = result(_inputs(net_debt=1e12), A)
    assert r.value_per_share is None and r.terminal_share is not None
    assert r.note is not None and r.note.code is NoteCode.NEGATIVE_DENOMINATOR
    assert "exceeds the DCF's enterprise value" in r.note.message


def test_no_price_means_no_implied_growth_with_a_reason() -> None:
    r = result(_inputs(price=None), A)
    assert r.value_per_share is not None and r.implied_growth is None
    assert r.note is not None and r.note.code is NoteCode.MISSING_INPUT
    assert r.note.message.startswith("implied_growth:")


def test_an_input_that_leaves_something_out_marks_the_result() -> None:
    lease = CellNote(code=NoteCode.INPUT_EXCLUDES, message="total_debt leaves out a finance lease")
    r = result(_inputs(notes={"net_debt": lease}), A)
    assert r.value_per_share is not None
    assert r.note == CellNote(code=NoteCode.INPUT_EXCLUDES, message=f"net_debt: {lease.message}")


def test_build_dcf_lists_inputs_and_who_set_the_assumptions(
    build: duckdb.DuckDBPyConnection,
) -> None:
    cik, ticker, mrq, _ = priced_company(build)
    fin_row(build, cik, "fcf", "ttm", mrq, value=5.0e8)
    fin_row(build, cik, "diluted_shares", "q", mrq, value=1.0e8, unit="shares")
    r = build_dcf(build.cursor(), cik, assumptions=defaults(CFG), set_by=AssumptionSetter.DEFAULT,
                  cfg=CFG, build_id="syn")  # fmt: skip
    assert r.ticker == ticker and r.set_by is AssumptionSetter.DEFAULT and r.build_id == "syn"
    assert [x.name for x in r.inputs] == ["fcf_ttm", "net_debt", "diluted_shares", "price"]
    nd = next(x.value for x in r.inputs if x.name == "net_debt")
    assert nd is not None
    want = dcf(fcf0=5.0e8, net_debt=nd, shares=1.0e8, growth=0.05, discount=0.09,
               terminal=0.025, years=10)  # fmt: skip
    if want.equity_value > 0:
        assert r.result.value_per_share == pytest.approx(want.value_per_share, rel=1e-12)
    with pytest.raises(AssumptionError):
        build_dcf(build.cursor(), cik, assumptions=A.model_copy(update={"growth": 0.9}),
                  set_by=AssumptionSetter.AGENT, cfg=CFG, build_id="syn")  # fmt: skip


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), float("-inf")])
def test_non_finite_assumptions_are_refused(bad: float) -> None:
    with pytest.raises(AssumptionError) as err:
        resolve(DcfAssumptions(growth=bad, discount_rate=0.09, terminal_growth=0.025), CFG)
    assert err.value.problems == ["Growth must be a finite number"]


def test_set_by_default_must_be_the_defaults(build: duckdb.DuckDBPyConnection) -> None:
    cik, *_ = priced_company(build)
    with pytest.raises(AssumptionError, match="set_by 'default'"):
        build_dcf(build.cursor(), cik, assumptions=A.model_copy(update={"growth": 0.25}),
                  set_by=AssumptionSetter.DEFAULT, cfg=CFG, build_id="syn")  # fmt: skip
    ok = build_dcf(build.cursor(), cik, assumptions=defaults(CFG).model_copy(update={"years": None}),
                   set_by=AssumptionSetter.DEFAULT, cfg=CFG, build_id="syn")  # fmt: skip
    assert ok.set_by is AssumptionSetter.DEFAULT


@pytest.mark.parametrize("shares", [0.0, -5.0])
def test_non_positive_shares_are_not_meaningful(shares: float) -> None:
    r = result(_inputs(diluted_shares=shares), A)
    assert r.value_per_share is None and r.note is not None
    assert r.note.code is NoteCode.NEGATIVE_DENOMINATOR and "diluted_shares" in r.note.message


def test_a_valued_result_keeps_its_exclusion_and_names_a_missing_implied_growth() -> None:
    lease = CellNote(code=NoteCode.INPUT_EXCLUDES, message="leaves out a finance lease")
    r = result(_inputs(price=None, notes={"net_debt": lease}), A)
    assert r.value_per_share is not None and r.implied_growth is None and r.note is not None
    assert r.note.code is NoteCode.INPUT_EXCLUDES
    assert "net_debt: leaves out a finance lease" in r.note.message
    assert "implied_growth:" in r.note.message
    r = result(_inputs(price=1e20), A)  # no growth in the search limits reaches it
    assert r.value_per_share is not None and r.note is not None
    assert r.note.message.startswith("implied_growth: no growth between")
