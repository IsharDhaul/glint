"""Claims: every figure with a value becomes one, and prose figures resolve to them (step 2)."""

import itertools

import duckdb
import pytest

from glint.research.claims import claims_from_digest, linked, unresolved
from glint.research.digest import Digest, FilingView, Quote
from tests.research.conftest import ACCN_10Q, TTM_END, company_cik, digest_for, plant_financials


@pytest.fixture
def digest(build: duckdb.DuckDBPyConnection) -> Digest:
    cik = company_cik(build)
    plant_financials(build, cik)
    return digest_for(build, cik)


def test_one_claim_per_figure_with_a_value(digest: Digest) -> None:
    counter = itertools.count()
    claims = claims_from_digest(digest, lambda: f"c{next(counter)}")
    valued = [f for f in digest.figures() if f.value is not None]
    assert [c.key for c in claims] == [f.key for f in valued]
    assert len({c.id for c in claims}) == len(claims)
    for c, f in zip(claims, valued, strict=True):
        assert (c.value, c.unit, c.source_kind, c.source_id, c.basis) == (
            f.value,
            f.unit,
            f.source_kind,
            f.source_id,
            f.basis,
        )
        assert (c.period_end, c.accession, c.filed) == (f.period_end, f.accession, f.filed)
        assert c.build_id == digest.build_id


def test_revenue_claim_names_its_filing(digest: Digest) -> None:
    rev = next(c for c in claims_from_digest(digest) if c.key == "line.revenue.ttm")
    assert (rev.value, rev.accession, rev.period_end) == (1_240_000_000.0, ACCN_10Q, TTM_END)


def test_prose_figures_resolve_to_claims(digest: Digest) -> None:
    text = "Revenue over the last twelve months was $1.24B, with free cash flow of $220M."
    assert unresolved(text, digest) == []
    # The same figure shown twice (the line item and the DCF's input) links both claims.
    assert linked(text, digest) == ["line.revenue.ttm", "line.fcf.ttm", "dcf.input.fcf_ttm"]


@pytest.mark.parametrize(
    "text",
    [
        "Revenue was $1.25B.",  # wrong digits
        "Revenue was $1.2B.",  # rounded: the model may not round
        "Revenue was 1.24%.",  # wrong unit
        "Margins were 99.97%.",  # nothing in the digest
        "The quarter ended 2025-06-30.",  # a date the digest never states
    ],
)
def test_unsupported_figures_are_caught(digest: Digest, text: str) -> None:
    assert unresolved(text, digest) != []


def test_provenance_dates_and_years_resolve(digest: Digest) -> None:
    assert unresolved(f"The latest quarter ended {TTM_END.isoformat()}.", digest) == []
    assert unresolved(f"Figures run to {TTM_END.year}.", digest) == []


def test_figures_inside_a_verbatim_quote_resolve(digest: Digest) -> None:
    quote = Quote(
        accession="0000000001-25-000001",
        document="x.htm",
        section="1",
        start=0,
        end=40,
        text="One customer accounted for 22% of sales.",
    )
    assert unresolved("One customer was 22% of sales.", digest) != []
    assert digest.filing is None
    with_quote = digest.model_copy(
        update={
            "filing": FilingView(
                form="10-K",
                accession=quote.accession,
                filed=TTM_END,
                report_date=None,
                url="https://www.sec.gov/",
                one_liner=quote,
                one_liner_null_reason=None,
                risk_headings=[],
                risk_headings_null_reason=None,
                customers=[],
                expiries=[],
                searched_null_reason=None,
            )
        }
    )
    assert unresolved("One customer was 22% of sales.", with_quote) == []
