"""The coherent synthetic pair (`fixtures/coherent.py`): SYNQ and its weak twin SYNW.

Their metrics come from the engine run on synthetic filings, so these tests recompute the ratios
by each metric's definition (config/metrics.yaml) from what the filings say, check the report
has no missing-data null, and check the seed alone decides the companies."""

from dataclasses import replace
from datetime import date
from itertools import pairwise
from pathlib import Path
from typing import Any

import duckdb
import polars as pl
import pytest

from glint.contracts.config import load_valuation
from glint.contracts.enums import Kind, NoteCode
from glint.contracts.metrics import MetricRegistry, load_registry
from glint.fixtures import coherent, synthetic
from glint.research.digest import Digest, build_digest, null_display
from glint.research.read import read_digest_inputs
from glint.research.suite import NO_FILING

SEED = 7


@pytest.fixture(scope="module")
def registry() -> MetricRegistry:
    return load_registry(treat_all_as_live=True)


@pytest.fixture(scope="module")
def pair(registry: MetricRegistry) -> coherent.CoherentBuild:
    return coherent.build(
        SEED, registry, as_of_fundamentals=synthetic.AS_OF, as_of_prices=synthetic.PRICES_AS_OF
    )


@pytest.fixture(scope="module")
def build_db(tmp_path_factory: pytest.TempPathFactory, registry: MetricRegistry) -> Path:
    """A small synthetic build with the pair, as `glint fixtures synthetic` writes one."""
    path = tmp_path_factory.mktemp("coherent") / "synthetic.duckdb"
    built = synthetic.generate(60, SEED, registry, coherent_pair=True)
    synthetic.write_build(built, registry, path, dcf_inputs=True)
    return path


def snapshot(pair: coherent.CoherentBuild, ticker: str) -> dict[str, Any]:
    rows = pair.metrics.snapshot.filter(pl.col("ticker") == ticker).to_dicts()
    assert len(rows) == 1
    return rows[0]


# --- What the filings say, by the metric definitions --------------------------------------------


class Filed:
    """One company's figures as its synthetic filings state them (whole dollars, as filed)."""

    def __init__(self, p: coherent.Profile) -> None:
        self.q = coherent._quarters(p)  # pyright: ignore[reportPrivateUsage]
        self.spec = coherent.price_spec(p)

    def flow(self, key: str, back: int = 0) -> float:
        """The four quarters ending `back` quarters before the latest (TTM)."""
        end = len(self.q) - back
        return sum(round(x.flows[key]) for x in self.q[end - 4 : end])

    def fy(self, key: str, year: int) -> float:
        return sum(round(x.flows[key]) for x in self.q if x.year == year)

    def at(self, key: str, back: int = 0) -> float:
        return float(round(self.q[len(self.q) - 1 - back].instants[key]))

    @property
    def market_cap(self) -> float:
        assert self.spec.close is not None
        return self.spec.close * self.at("shares")  # the cover count is the quarter-end count

    @property
    def net_debt(self) -> float:
        return (
            self.at("debt_current") + self.at("debt_noncurrent") - self.at("cash") - self.at("sti")
        )


def expected(f: Filed) -> dict[str, float]:
    rev, ni, op = f.flow("revenue"), f.flow("net_income"), f.flow("operating_income")
    fcf = f.flow("cfo") - f.flow("capex")
    cap = f.market_cap
    ev = cap + f.net_debt
    tax_rate = min(max(f.flow("tax") / f.flow("pretax"), 0.0), 0.35)

    def invested(back: int) -> float:
        return f.at("debt_current", back) + f.at("debt_noncurrent", back) + f.at("equity", back) \
            - f.at("cash", back) - f.at("sti", back)  # fmt: skip

    year_ago = 4
    last_q, year_ago_q = f.q[-1], f.q[-1 - year_ago]
    return {
        "revenue_ttm": rev,
        "price": f.spec.close or 0.0,
        "market_cap": cap,
        "net_debt": f.net_debt,
        "enterprise_value": ev,
        "gross_margin": f.flow("gross_profit") / rev,
        "operating_margin": op / rev,
        "net_margin": ni / rev,
        "fcf_margin": fcf / rev,
        "pe_ttm": cap / ni,
        "ev_ebit": ev / op,
        "ev_sales": ev / rev,
        "p_fcf": cap / fcf,
        "fcf_yield": fcf / cap,
        "dividend_yield": f.flow("dividends") / cap,
        "payout_ratio": f.flow("dividends") / ni,
        "revenue_growth_yoy": rev / f.flow("revenue", back=4) - 1,
        "revenue_cagr_3y": (f.fy("revenue", 2024) / f.fy("revenue", 2021)) ** (1 / 3) - 1,
        "revenue_cagr_5y": (f.fy("revenue", 2024) / f.fy("revenue", 2019)) ** (1 / 5) - 1,
        "current_ratio": f.at("current_assets") / f.at("current_liabilities"),
        "debt_to_equity": (f.at("debt_current") + f.at("debt_noncurrent")) / f.at("equity"),
        "interest_coverage": op / f.flow("interest"),
        "roe": ni / ((f.at("equity") + f.at("equity", year_ago)) / 2),
        "roic": op * (1 - tax_rate) / ((invested(0) + invested(year_ago)) / 2),
        "sbc_to_revenue": f.flow("sbc") / rev,
        "share_count_change_yoy": round(last_q.diluted_shares) / round(year_ago_q.diluted_shares)
        - 1,
    }


@pytest.mark.parametrize("profile", coherent.profiles(SEED), ids=lambda p: p.ticker)
def test_ratios_match_the_engine_s_definitions(
    pair: coherent.CoherentBuild, profile: coherent.Profile
) -> None:
    got = snapshot(pair, profile.ticker)
    for metric_id, want in expected(Filed(profile)).items():
        assert got[metric_id] == pytest.approx(want, rel=1e-6), metric_id


def test_the_twin_is_weak_and_the_quality_company_is_not(pair: coherent.CoherentBuild) -> None:
    q, w = snapshot(pair, "SYNQ"), snapshot(pair, "SYNW")
    for metric_id in ("roic", "operating_margin", "revenue_growth_yoy", "interest_coverage",
                      "return_12m"):  # fmt: skip
        assert q[metric_id] > w[metric_id], metric_id
    assert q["revenue_growth_yoy"] > 0 > w["revenue_growth_yoy"]
    assert q["dps_no_cut_5y"] is True and w["dps_no_cut_5y"] is False
    flags = pair.metrics.flags
    assert flags.filter(pl.col("cik") == coherent.cik_of(coherent.QUALITY)).is_empty()
    assert (
        "thin_coverage"
        in flags.filter(pl.col("cik") == coherent.cik_of(coherent.WEAK_TWIN))["flag_id"].to_list()
    )


def test_every_metric_has_a_value(pair: coherent.CoherentBuild, registry: MetricRegistry) -> None:
    """No null at all, and the only notes say an input was derived (fcf = CFO − capex, ...)."""
    for row in pair.metrics.snapshot.iter_rows(named=True):
        missing = [m.id for m in registry.live() if row[m.id] is None]
        assert missing == [], (row["ticker"], missing)
    assert set(pair.metrics.notes["code"].to_list()) <= {NoteCode.DERIVED_INPUT.value}


def test_fiscal_year_history_with_growth(pair: coherent.CoherentBuild) -> None:
    h = pair.metrics.history.filter(
        (pl.col("metric_id") == "revenue_ttm") & (pl.col("basis") == "fy")
    )
    for p in coherent.profiles(SEED):
        years = h.filter(pl.col("cik") == coherent.cik_of(p)).sort("period_end")
        assert years["period_end"].to_list() == [
            date(y, 12, 31) for y in range(coherent.FIRST_YEAR, coherent.LAST_FY + 1)
        ]
        values = years["value"].to_list()
        f = Filed(p)
        filed = [f.fy("revenue", y) for y in range(coherent.FIRST_YEAR, coherent.LAST_FY + 1)]
        assert values == pytest.approx(filed, abs=2)  # the 10-K's year, rounded once
        growth = [b / a - 1 for a, b in pairwise(values)]
        assert max(growth) - min(growth) > 0.01  # a history, not a straight line
        assert all(g > 0 for g in growth) if p.growth > 0 else all(g < 0 for g in growth)


def test_same_seed_same_companies(pair: coherent.CoherentBuild, registry: MetricRegistry) -> None:
    again = coherent.build(
        SEED, registry, as_of_fundamentals=synthetic.AS_OF, as_of_prices=synthetic.PRICES_AS_OF
    )
    assert again.metrics.snapshot.equals(pair.metrics.snapshot)
    assert again.metrics.notes.equals(pair.metrics.notes)
    assert again.metrics.history.equals(pair.metrics.history)
    assert again.financials.equals(pair.financials)
    assert again.bars.equals(pair.bars)
    other = coherent.profiles(SEED + 1)
    assert other != coherent.profiles(SEED)
    assert [p.ticker for p in other] == ["SYNQ", "SYNW"]


def test_the_pair_leaves_the_rest_of_the_build_alone(registry: MetricRegistry) -> None:
    plain = synthetic.generate(40, SEED, registry)
    with_pair = synthetic.generate(40, SEED, registry, coherent_pair=True)
    assert plain.coherent is None and with_pair.coherent is not None
    assert with_pair.values == plain.values
    assert with_pair.notes == plain.notes
    assert with_pair.flags == plain.flags


def test_labelled_synthetic_everywhere(build_db: Path) -> None:
    with duckdb.connect(str(build_db), read_only=True) as con:
        rows = con.execute(
            "SELECT cik, name, kind, sic_description FROM companies WHERE cik >= '9100000000'"
        ).fetchall()
        assert [r[0] for r in rows] == ["9100000001", "9100000002"]
        for _, name, kind, sic in rows:
            assert name.startswith("Synthetic ") and kind == Kind.SYNTHETIC.value
            assert sic.startswith("Synthetic SIC")
        accns = con.execute(
            "SELECT DISTINCT source_accn FROM financials WHERE cik >= '9100000000'"
        ).fetchall()
        assert accns and all(a.startswith("91000000") for (a,) in accns)
        assert con.execute(
            "SELECT DISTINCT kind FROM metrics_snapshot WHERE cik >= '9100000000'"
        ).fetchall() == [("synthetic",)]
        meta = dict(con.execute("SELECT key, value FROM build_meta").fetchall())
        assert meta["synthetic"] == "true"


# --- The report ---------------------------------------------------------------------------------


def digest(build_db: Path, cik: str, registry: MetricRegistry) -> Digest:
    with duckdb.connect(str(build_db), read_only=True) as con:
        inputs = read_digest_inputs(
            con, cik, registry=registry, build_id=synthetic.BUILD_ID,
            valuation=load_valuation(), filing=None, filing_null_reason=NO_FILING,
        )  # fmt: skip
    return build_digest(inputs)


@pytest.mark.parametrize("profile", coherent.PROFILES, ids=lambda p: p.ticker)
def test_the_report_has_no_missing_data(
    build_db: Path, registry: MetricRegistry, profile: coherent.Profile
) -> None:
    d = digest(build_db, coherent.cik_of(profile), registry)
    missing = [
        (f.key, f.note.message if f.note else None)
        for f in d.figures()
        if f.value is None and null_display(f.note) == "—"
    ]
    assert missing == []
    assert d.valuation.dcf is not None and d.valuation.comps is not None
    assert d.catalysts.next_filing is not None
    assert {s.metric_id for s in d.history} >= {"revenue_ttm", "operating_margin", "roic"}
    assert all(len(s.points) == 5 for s in d.history)  # five fiscal years, every one filed
    # The DCF reads the engine's own TTM free cash flow and diluted shares.
    dcf_inputs = {f.key: f.value for f in d.valuation.dcf.inputs}
    snap_fcf = digest_value(d, "metric.fcf_yield")
    snap_cap = digest_value(d, "metric.market_cap")
    assert dcf_inputs["dcf.input.fcf_ttm"] == pytest.approx(snap_fcf * snap_cap, rel=1e-9)


def digest_value(d: Digest, key: str) -> float:
    hit = [f.value for f in d.figures() if f.key == key]
    assert hit and hit[0] is not None, key
    return hit[0]


def test_a_seed_moves_the_figures_not_the_shape() -> None:
    for seed in range(5):
        q, w = coherent.profiles(seed)
        assert q.growth > 0 > w.growth and q.operating_margin > 2 * w.operating_margin
        assert replace(q, **{k: getattr(coherent.QUALITY, k) for k in coherent.NUDGES},
                       year_growth=()) == coherent.QUALITY  # fmt: skip
