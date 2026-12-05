"""The digest: a pure function of the build, every figure with its source (WT-29 step 1)."""

from dataclasses import replace
from datetime import date

import duckdb
import orjson
import pytest

from glint.contracts.enums import Basis, ClaimSource, NoteCode, Unit
from glint.filingtext.config import load_config
from glint.filingtext.fetch import FetchedFiling
from glint.filingtext.service import document_text, extract_folder
from glint.fixtures.sec_text import FIXTURE_DIR, materialize
from glint.llm import format as fmt
from glint.research.digest import DIGEST_VERSION, build_digest, parse_percent
from tests.research.conftest import (
    ACCN_10K,
    ACCN_10Q,
    FY_END,
    TTM_END,
    company_cik,
    digest_for,
    inputs_for,
    plant_financials,
)


def test_line_items_carry_their_filing(build: duckdb.DuckDBPyConnection) -> None:
    cik = company_cik(build)
    plant_financials(build, cik)
    d = digest_for(build, cik)
    by_key = {f.key: f for f in d.figures()}
    rev = by_key["line.revenue.ttm"]
    assert rev.value == 1_240_000_000.0
    assert rev.display == "$1.24B" == fmt.format_usd(1_240_000_000.0)
    assert (rev.period_end, rev.accession, rev.filed) == (TTM_END, ACCN_10Q, date(2025, 10, 30))
    assert rev.source_kind is ClaimSource.LINE_ITEM and rev.basis is Basis.TTM
    cash = by_key["line.cash.mrq"]
    assert "(TagCash)" in cash.source_id and cash.basis is Basis.MRQ
    assert "derived" in by_key["line.fcf.ttm"].source_id


def test_missing_values_say_why_and_never_get_a_number(build: duckdb.DuckDBPyConnection) -> None:
    cik = company_cik(build)
    plant_financials(build, cik)
    sbc = {f.key: f for f in digest_for(build, cik).figures()}["line.sbc.ttm"]
    assert sbc.value is None and sbc.display == "—"
    assert sbc.note is not None and sbc.note.code is NoteCode.MISSING_INPUT


def test_history_points_are_sourced_from_the_annual_filing(
    build: duckdb.DuckDBPyConnection,
) -> None:
    cik = company_cik(build)
    plant_financials(build, cik)
    build.execute("DELETE FROM metric_history WHERE cik = ? AND metric_id = 'revenue_ttm'", [cik])
    build.execute(
        "INSERT INTO metric_history VALUES (?, 'revenue_ttm', 'fy', ?, 1100000000.0),"
        " (?, 'revenue_ttm', 'fy', ?, 1000000000.0)",
        [cik, FY_END, cik, date(2023, 12, 31)],
    )
    d = digest_for(build, cik)
    series = next(s for s in d.history if s.metric_id == "revenue_ttm")
    last = series.points[-1]
    assert last.key == f"history.revenue_ttm.fy.{FY_END.isoformat()}"
    assert (last.accession, last.filed, last.basis) == (ACCN_10K, date(2025, 2, 20), Basis.FY)
    ends = [p.period_end for p in series.points if p.period_end is not None]
    assert ends == sorted(ends) and len(ends) == len(series.points)


def test_metric_figures_match_the_snapshot_and_its_notes(build: duckdb.DuckDBPyConnection) -> None:
    cik = company_cik(build)
    d = digest_for(build, cik)
    snap = build.execute(
        "SELECT roic, pe_ttm FROM metrics_snapshot WHERE cik = ?", [cik]
    ).fetchone()
    assert snap is not None
    figs = {f.key: f for f in d.figures()}
    for key, raw in (("metric.roic", snap[0]), ("metric.pe_ttm", snap[1])):
        f = figs[key]
        assert f.value == (None if raw is None else float(raw))
        if raw is not None:
            assert f.display == fmt.format_value(f.unit, float(raw))


def test_valuation_is_comps_and_the_base_case_dcf(build: duckdb.DuckDBPyConnection) -> None:
    cik = company_cik(build)
    plant_financials(build, cik)
    d = digest_for(build, cik)
    v = d.valuation
    assert v.comps is not None and v.comps.peer_rule
    assert v.dcf is not None and v.dcf.set_by.value == "default"
    assert all(f.choice for f in v.dcf.assumptions)
    assert {f.key for f in v.dcf.result} == {
        "dcf.value_per_share",
        "dcf.terminal_share",
        "dcf.implied_growth",
    }


def test_digest_is_pure_and_versioned(build: duckdb.DuckDBPyConnection) -> None:
    cik = company_cik(build)
    plant_financials(build, cik)
    i = inputs_for(build, cik)
    a, b = build_digest(i), build_digest(i)
    assert a == b and a.version == DIGEST_VERSION
    keys = [f.key for f in a.figures()]
    assert len(keys) == len(set(keys))
    assert a.filing is None and a.filing_null_reason == "not fetched in tests"


def test_next_filing_deadline_is_a_dated_claim(build: duckdb.DuckDBPyConnection) -> None:
    cik = company_cik(build)
    plant_financials(build, cik)
    build.execute(
        "UPDATE companies SET filer_category = 'Large accelerated filer', fiscal_year_end = '1231'"
        " WHERE cik = ?",
        [cik],
    )
    c = digest_for(build, cik).catalysts
    assert c.next_filing is not None, c.next_filing_null_reason
    # Last period 2025-09-30 → next is the fiscal year end 2025-12-31 → 10-K 60 days later.
    assert c.next_filing.period_end == date(2026, 3, 1)
    assert c.next_filing.unit is Unit.DAYS
    assert c.next_filing_text is not None and "10-K" in c.next_filing_text


def test_synthetic_filer_category_has_no_deadline(build: duckdb.DuckDBPyConnection) -> None:
    cik = company_cik(build)
    plant_financials(build, cik)
    c = digest_for(build, cik).catalysts
    assert c.next_filing is None
    assert c.next_filing_null_reason is not None and "synthetic" in c.next_filing_null_reason


@pytest.mark.parametrize(
    ("text", "value"), [("22%", 0.22), ("10.5%", 0.105), ("12 percent", 0.12), ("n/a", None)]
)
def test_parse_percent(text: str, value: float | None) -> None:
    assert parse_percent(text) == value


def test_filing_quotes_are_verbatim_at_their_offsets(
    build: duckdb.DuckDBPyConnection, tmp_path_factory: pytest.TempPathFactory
) -> None:
    """Filing excerpts reach the digest unchanged: text at [start, end) of the named document."""
    fixture = FIXTURE_DIR / "AAPL-10-K"
    folder = materialize(fixture, tmp_path_factory.mktemp("raw"))
    name = orjson.loads((fixture / "fixture.json").read_bytes())["name"]
    ft = extract_folder(FetchedFiling.from_folder(folder), load_config(), name)
    cik = company_cik(build)
    i = inputs_for(build, cik)
    d = build_digest(replace(i, filing=ft, filing_null_reason=None))
    assert d.filing is not None and d.filing.accession == ft.accession
    quotes = d.quotes()
    assert quotes, "the AAPL 10-K has a one-liner and risk headings"
    for q in quotes:
        assert document_text(folder, q.document)[q.start : q.end] == q.text
    assert ft.accession in d.accessions()


def test_a_line_item_that_stopped_isnt_shown_as_current(build: duckdb.DuckDBPyConnection) -> None:
    """KO stopped tagging short-term investments in 2020: no 2020 value beside 2026 figures."""
    cik = company_cik(build)
    plant_financials(build, cik)
    build.execute(
        "INSERT INTO financials VALUES (?, 'st_investments', 'mrq', ?, NULL, 2.3e9, 'USD',"
        " 'MarketableSecuritiesCurrent', '0000000001-21-000008', ?, 2.3e9, ?, false)",
        [cik, date(2020, 12, 31), date(2021, 2, 25), date(2021, 2, 25)],
    )
    st = {f.key: f for f in digest_for(build, cik).figures()}["line.st_investments.mrq"]
    assert st.value is None and st.display == "—"
    assert st.note is not None and "last reported for 2020-12-31" in st.note.message
