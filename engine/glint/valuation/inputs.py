"""Valuation inputs straight from the build (WT-25 step 1), each with its source.

- **Free cash flow, TTM:** the `fcf` row (CFO − capex) at the company's TTM end, the latest TTM
  end across its line items (the metrics stage's rule, so flows never mix periods).
- **Net debt:** the build's `net_debt` metric with its note (MRQ; finance leases where the filing
  presents them outside debt; untagged short-term investments count as none). Never re-derived.
- **Diluted shares:** the diluted weighted-average count for the latest period, the 3-month count
  where filed, else the fiscal year's (Q4 is never filed). Split-adjusted for splits after the
  filing was issued (statements already reflect a split made before they're issued), up to the
  price date, as the build's market cap does.
- **Price:** the build's close (tier 2) and its date.

Reads only. Nothing here estimates or fills: a missing input is `None` with a reason.
"""

from dataclasses import dataclass, field
from datetime import date

import duckdb

from glint.contracts.api import CellNote
from glint.contracts.enums import NoteCode, Unit
from glint.contracts.valuation import ValuationInput
from glint.financials.concepts import load_concepts

# Sector or price-basis reasons that make an enterprise-value view not meaningful; read from the
# build's own `enterprise_value` note, so the valuation agrees with the metric.
EV_NOT_MEANINGFUL = frozenset({NoteCode.NOT_APPLICABLE_SECTOR, NoteCode.FOREIGN_PRICE_BASIS})


@dataclass(frozen=True)
class Company:
    cik: str
    ticker: str
    name: str
    display_name: str | None
    sector: str
    sic: int | None
    kind: str
    is_up_c: bool


@dataclass(frozen=True)
class Inputs:
    company: Company
    fcf_ttm: float | None
    net_debt: float | None
    diluted_shares: float | None
    price: float | None
    price_date: date | None
    listed: list[ValuationInput]
    # Why a DCF isn't meaningful here (sector, price basis) or can't run (a missing input).
    blocker: CellNote | None = None
    notes: dict[str, CellNote] = field(default_factory=dict[str, CellNote])


def company(cur: duckdb.DuckDBPyConnection, cik: str) -> Company:
    row = cur.execute(
        "SELECT c.cik, coalesce(s.ticker, c.primary_ticker, c.tickers[1]), c.name, c.display_name,"
        " c.sector, c.sic, c.kind, c.is_up_c"
        " FROM companies c LEFT JOIN metrics_snapshot s USING (cik) WHERE c.cik = ?",
        [cik],
    ).fetchone()
    if row is None:
        raise KeyError(cik)
    return Company(*row)


def _note(cur: duckdb.DuckDBPyConnection, cik: str, metric_id: str) -> CellNote | None:
    row = cur.execute(
        "SELECT code, message FROM metric_notes WHERE cik = ? AND metric_id = ?", [cik, metric_id]
    ).fetchone()
    return CellNote(code=NoteCode(row[0]), message=row[1]) if row else None


def _ttm_fcf(
    cur: duckdb.DuckDBPyConnection, cik: str
) -> tuple[float | None, date | None, str | None, CellNote | None]:
    end = cur.execute(
        "SELECT max(period_end) FROM financials WHERE cik = ? AND basis = 'ttm'", [cik]
    ).fetchone()
    ttm_end: date | None = end[0] if end else None
    if ttm_end is None:
        missing = CellNote(code=NoteCode.MISSING_INPUT, message="fcf_ttm: no TTM figures filed")
        return None, None, None, missing
    row = cur.execute(
        "SELECT value, source_accn, derived FROM financials"
        " WHERE cik = ? AND line_item = 'fcf' AND basis = 'ttm' AND period_end = ?",
        [cik, ttm_end],
    ).fetchone()
    if row is None:
        return (
            None,
            ttm_end,
            None,
            CellNote(
                code=NoteCode.MISSING_INPUT,
                message=f"fcf_ttm: nothing for the TTM ending {ttm_end}",
            ),
        )
    value, accn, derived = row
    note = (
        CellNote(code=NoteCode.DERIVED_INPUT, message="fcf_ttm = CFO − capex, TTM (derived)")
        if derived
        else None
    )
    return float(value), ttm_end, accn, note


def _shares(
    cur: duckdb.DuckDBPyConnection, cik: str, ticker: str, mrq: date | None, price_date: date | None
) -> tuple[float | None, date | None, str | None, CellNote | None]:
    row = cur.execute(
        "SELECT value, period_end, source_accn, filed"
        " FROM financials WHERE cik = ? AND line_item = 'diluted_shares' AND basis IN ('q', 'fy')"
        " ORDER BY period_end DESC, CASE basis WHEN 'q' THEN 0 ELSE 1 END LIMIT 1",
        [cik],
    ).fetchone()
    if row is None:
        return (
            None,
            None,
            None,
            CellNote(code=NoteCode.MISSING_INPUT, message="diluted_shares: not reported"),
        )
    value, end, accn, filed = row
    # The market-cap rule's limit (config/concepts.yaml), so both agree on a stale count.
    stale_days = load_concepts().params.shares_stale_days
    if mrq is not None and (mrq - end).days > stale_days:
        return (
            None,
            end,
            accn,
            CellNote(
                code=NoteCode.STALE_DATA,
                message=f"diluted_shares: latest count is for {end},"
                f" more than {stale_days} days before the balance sheet ({mrq})",
            ),
        )
    shares = float(value)
    after = filed or end
    splits = cur.execute(
        "SELECT execution_date, split_from, split_to FROM price_splits WHERE ticker = ?"
        " AND execution_date > ? AND execution_date <= coalesce(?, DATE '9999-12-31')"
        " ORDER BY execution_date",
        [ticker, after, price_date],
    ).fetchall()
    note = None
    if splits:
        for split in splits:
            shares *= split[2] / split[1]
        said = ", ".join(f"{t:g}-for-{f:g} on {d}" for d, f, t in splits)
        note = CellNote(
            code=NoteCode.DERIVED_INPUT,
            message=f"diluted_shares adjusted for splits after the filing ({said})",
        )
    return shares, end, accn, note


def _source_accn(cur: duckdb.DuckDBPyConnection, cik: str, mrq: date | None) -> str | None:
    """The accession of the balance sheet net debt was read from (total debt, else cash)."""
    if mrq is None:
        return None
    row = cur.execute(
        "SELECT source_accn FROM financials WHERE cik = ? AND basis = 'mrq' AND period_end = ?"
        " AND line_item IN ('total_debt', 'cash')"
        " ORDER BY CASE line_item WHEN 'total_debt' THEN 0 ELSE 1 END LIMIT 1",
        [cik, mrq],
    ).fetchone()
    return row[0] if row else None


def read_inputs(cur: duckdb.DuckDBPyConnection, cik: str) -> Inputs:
    """Every DCF input for one company from the build, each listed with its source."""
    co = company(cur, cik)
    snap = cur.execute(
        "SELECT net_debt, price, as_of_prices, as_of_fundamentals FROM metrics_snapshot"
        " WHERE cik = ?",
        [cik],
    ).fetchone()
    net_debt, price, price_date, _ = snap if snap else (None, None, None, None)
    # The balance-sheet date (the share count excluded: cover pages are dated later), not
    # as_of_fundamentals, which is the later of it and the TTM end.
    bs = cur.execute(
        "SELECT max(period_end) FROM financials WHERE cik = ? AND basis = 'mrq'"
        " AND line_item <> 'shares_outstanding'",
        [cik],
    ).fetchone()
    mrq: date | None = bs[0] if bs else None
    notes: dict[str, CellNote] = {}

    fcf, ttm_end, fcf_accn, fcf_note = _ttm_fcf(cur, cik)
    shares, shares_end, shares_accn, shares_note = _shares(cur, cik, co.ticker, mrq, price_date)
    nd_note = _note(cur, cik, "net_debt")
    if net_debt is None and nd_note is None:
        nd_note = CellNote(code=NoteCode.MISSING_INPUT, message="net_debt: not in this build")
    if shares_note is None and co.is_up_c:
        shares_note = CellNote(
            code=NoteCode.INPUT_EXCLUDES,
            message="Up-C: the diluted count may leave out units exchangeable into Class A shares",
        )
    price_note = (
        None
        if price is not None
        else _note(cur, cik, "price")
        or CellNote(code=NoteCode.MISSING_INPUT, message="price: no close in this build")
    )
    for name, note in (
        ("fcf_ttm", fcf_note),
        ("net_debt", nd_note),
        ("diluted_shares", shares_note),
        ("price", price_note),
    ):
        if note is not None:
            notes[name] = note

    listed = [
        ValuationInput(
            name="fcf_ttm", value=fcf, unit=Unit.USD, source="financials: fcf (CFO − capex), TTM",
            period_end=ttm_end, accession=fcf_accn, note=fcf_note,
        ),
        ValuationInput(
            name="net_debt", value=net_debt, unit=Unit.USD,
            source="metric net_debt: total debt − cash − short-term investments, MRQ",
            period_end=mrq, accession=_source_accn(cur, cik, mrq), note=nd_note,
        ),
        ValuationInput(  # Unit.SCORE: a plain count (Unit has no shares member)
            name="diluted_shares", value=shares, unit=Unit.SCORE,
            source="financials: diluted_shares (diluted weighted average), latest period",
            period_end=shares_end, accession=shares_accn, note=shares_note,
        ),
        ValuationInput(
            name="price", value=price, unit=Unit.USD,
            source=f"close of {co.ticker} (tier 2: market data)",
            period_end=price_date, accession=None, note=price_note,
        ),
    ]  # fmt: skip

    ev_note = _note(cur, cik, "enterprise_value")
    blocker: CellNote | None = None
    if ev_note is not None and ev_note.code in EV_NOT_MEANINGFUL:
        blocker = ev_note
    else:
        for name in ("fcf_ttm", "net_debt", "diluted_shares"):
            note = notes.get(name)
            value = {"fcf_ttm": fcf, "net_debt": net_debt, "diluted_shares": shares}[name]
            if value is None and note is not None:
                blocker = note
                break
    return Inputs(
        company=co, fcf_ttm=fcf, net_debt=net_debt, diluted_shares=shares, price=price,
        price_date=price_date, listed=listed, blocker=blocker, notes=notes,
    )  # fmt: skip
