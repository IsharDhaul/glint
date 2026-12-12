"""The research recording suite: `glint llm record glint.research.suite:run` (costs about $0.10).

It writes a narrative for one company of a deterministic synthetic build (seed 7), with a few
hand-made filing rows and a filer category, so the eight section calls are byte-identical every
time. The tests replay those recordings through `make_report` (`tests/research/test_report.py`),
which sends exactly these requests. Nothing here is real data: "Synthetic Co" names, SYN tickers,
made-up accessions.

The suite writes no report: recording only saves the model's answers (and meters the calls).
"""

import tempfile
from datetime import date
from pathlib import Path
from typing import Any

import duckdb

from glint.contracts.config import load_valuation
from glint.contracts.metrics import load_registry
from glint.fixtures.synthetic import generate, write_build
from glint.llm.client import Completion, Gateway
from glint.research.digest import Digest, DigestInputs, build_digest
from glint.research.narrative import write_narrative
from glint.research.read import read_digest_inputs

SUITE = "research_suite_run"  # the recordings folder `resolve_suite` names for this module
N, SEED = 60, 7
BUILD_ID = "synthetic"
NO_FILING = "synthetic build: no filing text"  # part of the model view, so of every request
ACCN_10K = "0009000001-25-000010"
ACCN_10Q = "0009000001-25-000031"
TTM_END = date(2025, 9, 30)
FY_END = date(2024, 12, 31)

TTM = {
    "revenue": 1_240_000_000.0,
    "gross_profit": 760_000_000.0,
    "operating_income": 210_000_000.0,
    "net_income": 150_000_000.0,
    "cfo": 260_000_000.0,
    "capex": 40_000_000.0,
    "fcf": 220_000_000.0,
    "sbc": 35_000_000.0,
}
MRQ = {
    "cash": 300_000_000.0,
    "total_debt": 500_000_000.0,
    "equity": 900_000_000.0,
    "total_assets": 2_100_000_000.0,
}


def write_suite_build(path: Path, *, coherent_pair: bool = False) -> str:
    """The synthetic build the suite and its tests read; returns the company's CIK.

    `coherent_pair`: add the two companies the engine computes from synthetic filings
    (`fixtures/coherent.py`: SYNQ and its weak twin SYNW), so a report, a pitch or a debate can
    run on figures that agree. Off for this suite's recordings: the pair would join other
    companies' peer groups, and every recorded request would change."""
    registry = load_registry(treat_all_as_live=True)
    write_build(generate(N, SEED, registry, coherent_pair=coherent_pair), registry, path)
    con = duckdb.connect(str(path))
    try:
        row = con.execute(
            "SELECT c.cik FROM companies c JOIN metrics_snapshot s USING (cik)"
            " WHERE NOT c.is_foreign_filer AND s.market_cap IS NOT NULL ORDER BY c.cik LIMIT 1"
        ).fetchone()
        assert row is not None
        cik: str = row[0]
        rows: list[list[Any]] = []
        for item, v in TTM.items():
            rows.append(
                [
                    cik,
                    item,
                    "ttm",
                    TTM_END,
                    None,
                    v,
                    None,
                    ACCN_10Q,
                    date(2025, 10, 30),
                    item == "fcf",
                ]
            )
        for item, v in MRQ.items():
            rows.append(
                [
                    cik,
                    item,
                    "mrq",
                    TTM_END,
                    None,
                    v,
                    f"Tag{item}",
                    ACCN_10Q,
                    date(2025, 10, 30),
                    item == "total_debt",
                ]
            )
        rows.append(
            [
                cik,
                "revenue",
                "fy",
                FY_END,
                None,
                1_100_000_000.0,
                "Revenues",
                ACCN_10K,
                date(2025, 2, 20),
                False,
            ]
        )
        con.executemany(
            "INSERT INTO financials (cik, line_item, basis, period_end, period_start, value,"
            " unit, source_tag, source_accn, filed, first_filed_value, first_filed_date, derived)"
            " VALUES (?, ?, ?, ?, ?, ?, 'USD', ?, ?, ?, NULL, NULL, ?)",
            [[*r[:5], r[5], r[6], r[7], r[8], r[9]] for r in rows],
        )
        con.execute(
            "UPDATE companies SET filer_category = 'Large accelerated filer',"
            " fiscal_year_end = '1231' WHERE cik = ?",
            [cik],
        )
    finally:
        con.close()
    return cik


def suite_inputs(path: Path, cik: str) -> DigestInputs:
    con = duckdb.connect(str(path), read_only=True)
    try:
        return read_digest_inputs(
            con,
            cik,
            registry=load_registry(treat_all_as_live=True),
            build_id=BUILD_ID,
            valuation=load_valuation(),
            filing=None,
            filing_null_reason=NO_FILING,
        )
    finally:
        con.close()


def suite_digest(path: Path, cik: str) -> Digest:
    return build_digest(suite_inputs(path, cik))


def synthetic_tickers(path: Path) -> set[str]:
    con = duckdb.connect(str(path), read_only=True)
    try:
        return {t for (t,) in con.execute("SELECT unnest(tickers) FROM companies").fetchall()}
    finally:
        con.close()


def run(gateway: Gateway, run_id: str) -> list[Completion[Any]]:
    """The eight section calls for the suite company (what the replay tests send)."""
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "suite.duckdb"
        cik = write_suite_build(path)
        digest = suite_digest(path, cik)
        known = synthetic_tickers(path)
        narrative = write_narrative(
            gateway, digest, run_id=run_id, report_id=run_id, tickers=lambda t: t in known
        )
    return list(narrative.completions)
