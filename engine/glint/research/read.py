"""Gathering `DigestInputs` for one company: the build, valuation and filing text (the I/O edge).

Everything comes from the build's own tables (`companies`, `financials`, `metrics_snapshot`,
`metric_notes`, `metric_history`, `flags`, `price_stats`) and from WT-25's comps and DCF, run on
the same cursor with the configured defaults. Filing text is passed in already read (it may need
the network, which only the caller may use).

Sources. A line item's source is its latest row for the basis (period end, accession, filed). A
metric's source is the latest period among the line items it reads (its inputs, expanded through
any metrics it uses), and the filing filed last at that period; a metric that reads a close is
dated by the price date. A flag's evidence is sourced the same way, from its key.
"""

import json
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

import duckdb

from glint.contracts.api import CellNote, FlagOut
from glint.contracts.config import ValuationConfig
from glint.contracts.enums import AssumptionSetter, Basis, FlagId, FlagSeverity, LineItem, NoteCode
from glint.contracts.metrics import MetricRegistry
from glint.filingtext.models import FilingText
from glint.metrics.params import load_thresholds
from glint.research.deadlines import next_filing
from glint.research.digest import (
    LINE_ITEMS,
    Company,
    DigestInputs,
    HistoryValue,
    LineValue,
    MetricCell,
    Source,
)
from glint.valuation.comps import build_comps
from glint.valuation.service import AssumptionError, build_dcf, defaults

LINE_ITEM_IDS = frozenset(i.value for i in LineItem)
SHOWN: dict[Basis, frozenset[str]] = {
    b: frozenset(i for i, basis, _ in LINE_ITEMS if basis is b) for b in (Basis.TTM, Basis.MRQ)
}
PRICE_FIELDS = frozenset({"close", "volume"})
NO_SOURCE = Source(None, None, None)


@dataclass(frozen=True)
class FinRow:
    item: str
    basis: str
    period_end: date
    value: float | None
    tag: str | None
    accn: str | None
    filed: date | None
    derived: bool
    first_filed: date | None = None


def _fin_rows(cur: duckdb.DuckDBPyConnection, cik: str) -> list[FinRow]:
    rows = cur.execute(
        "SELECT line_item, basis, period_end, value, source_tag, source_accn, filed, derived,"
        " first_filed_date FROM financials WHERE cik = ? ORDER BY period_end",
        [cik],
    ).fetchall()
    return [FinRow(*r) for r in rows]


class Financials:
    """One company's `financials` rows, with the source lookups the digest needs."""

    def __init__(self, rows: list[FinRow]) -> None:
        self.rows = rows
        self._latest: dict[tuple[str, str], FinRow] = {}
        for r in rows:  # ordered by period_end, so the last one wins
            self._latest[(r.item, r.basis)] = r

    def latest(self, item: str, basis: str) -> FinRow | None:
        return self._latest.get((item, basis))

    def current_end(self, basis: str, items: frozenset[str]) -> date | None:
        """The company's latest period end on a basis, among `items` (the ones the digest shows),
        so a stray row for some other item can't make every shown item look stale."""
        ends = [r.period_end for r in self.rows if r.basis == basis and r.item in items]
        return max(ends, default=None)

    def at(self, items: Iterable[str], basis: str, end: date) -> list[FinRow]:
        wanted = set(items)
        return [
            r for r in self.rows if r.item in wanted and r.basis == basis and r.period_end == end
        ]

    def source(self, items: Iterable[str], bases: Iterable[str]) -> Source:
        """The latest period among `items` on `bases`, and the filing filed last at it."""
        items, bases = set(items), set(bases)
        found = [self._latest[(i, b)] for i in items for b in bases if (i, b) in self._latest]
        if not found:
            return NO_SOURCE
        end = max(r.period_end for r in found)
        at_end = [r for r in found if r.period_end == end and r.accn]
        if not at_end:
            return Source(end, None, None)
        last = max(at_end, key=lambda r: (r.filed or date.min, r.accn or ""))
        return Source(end, last.accn, last.filed)

    def fy_source(self, items: Iterable[str], end: date) -> Source:
        at = [r for r in self.at(items, "fy", end) if r.accn]
        if not at:
            return Source(end, None, None)
        last = max(at, key=lambda r: (r.filed or date.min, r.accn or ""))
        return Source(end, last.accn, last.filed)


def expand_inputs(registry: MetricRegistry, metric_id: str) -> tuple[set[str], bool]:
    """(the line items a metric reads, through any metrics it uses; whether it reads a price)."""
    items: set[str] = set()
    priced = False
    seen: set[str] = set()
    stack = [metric_id]
    while stack:
        mid = stack.pop()
        if mid in seen:
            continue
        seen.add(mid)
        d = registry.get(mid)
        if d is None:
            continue
        for x in d.inputs:
            if x in LINE_ITEM_IDS:
                items.add(x)
            elif x in PRICE_FIELDS:
                priced = True
            elif x in registry:
                stack.append(x)
    return items, priced


_BASES: dict[Basis, tuple[str, ...]] = {
    Basis.TTM: ("ttm",),
    Basis.MRQ: ("mrq",),
    Basis.FY: ("fy",),
    Basis.Q: ("q", "ttm"),
    Basis.MIXED: ("ttm", "mrq"),
    Basis.DAILY: (),
    Basis.BUILD: ("ttm", "mrq"),
}


def metric_source(
    fin: Financials, registry: MetricRegistry, metric_id: str, price_date: date | None
) -> Source:
    d = registry.get(metric_id)
    if d is None:
        return NO_SOURCE
    items, priced = expand_inputs(registry, metric_id)
    src = fin.source(items, _BASES[d.basis]) if items else NO_SOURCE
    if priced:
        return Source(price_date, src.accession, src.filed)
    return src


# Flag evidence computed by the flag rule from other build values: the metric it rests on.
_EVIDENCE_BASIS = {
    "dso_change_yoy": "dso",
    "inventory_minus_revenue_growth": "revenue_growth_yoy",
    "market_cap_to_adv": "market_cap",
    "avg_dollar_volume_recent": "avg_dollar_volume_3m",
    "adv_sessions": "avg_dollar_volume_3m",
}


def evidence_source(
    fin: Financials,
    registry: MetricRegistry,
    key: str,
    evidence: dict[str, object],
    price_date: date | None,
) -> Source:
    """Where a flag's evidence value was filed: a metric's source, an item_fy0/_fy1/_mrq row,
    a restated line item's row (`value` now, `first_filed_value` when first filed), or the
    metric a flag-computed ratio rests on."""
    if key in registry:
        return metric_source(fin, registry, key, price_date)
    if key in ("value", "first_filed_value", "change"):
        item, end = evidence.get("line_item"), evidence.get("period_end")
        if isinstance(item, str) and isinstance(end, str):
            when = date.fromisoformat(end)
            rows = [r for r in fin.rows if r.item == item and r.period_end == when]
            if rows:
                r = max(rows, key=lambda r: r.filed or date.min)
                if key == "first_filed_value":
                    return Source(when, None, r.first_filed)
                return Source(when, r.accn, r.filed)
            return Source(when, None, None)
    for suffix, basis in (("_fy0", "fy"), ("_fy1", "fy"), ("_mrq", "mrq")):
        if key.endswith(suffix) and (item := key.removesuffix(suffix)) in LINE_ITEM_IDS:
            rows = sorted(
                (r for r in fin.rows if r.item == item and r.basis == basis),
                key=lambda r: r.period_end,
            )
            if suffix == "_fy1":
                rows = rows[:-1]
            if rows:
                r = rows[-1]
                return Source(r.period_end, r.accn, r.filed)
    if (base := _EVIDENCE_BASIS.get(key)) is not None:
        return metric_source(fin, registry, base, price_date)
    return NO_SOURCE


def _company(cur: duckdb.DuckDBPyConnection, cik: str) -> Company:
    row = cur.execute(
        "SELECT coalesce(s.ticker, c.primary_ticker, c.tickers[1]), c.cik, c.name, c.display_name,"
        " c.sector, c.sic_description, c.exchange, c.kind, c.fiscal_year_end, c.filer_category,"
        " c.is_foreign_filer, c.is_reit"
        " FROM companies c LEFT JOIN metrics_snapshot s USING (cik) WHERE c.cik = ?",
        [cik],
    ).fetchone()
    if row is None:
        raise KeyError(cik)
    keys = (
        "ticker",
        "cik",
        "name",
        "display_name",
        "sector",
        "sic_description",
        "exchange",
        "kind",
        "fiscal_year_end",
        "filer_category",
        "is_foreign_filer",
        "is_reit",
    )
    return Company.model_validate(dict(zip(keys, row, strict=True)))


def _as_of(cur: duckdb.DuckDBPyConnection) -> tuple[datetime | None, date | None]:
    meta = dict(cur.execute("SELECT key, value FROM build_meta").fetchall())
    f = meta.get("as_of_fundamentals")
    p = meta.get("as_of_prices")
    return (
        datetime.fromisoformat(f) if f else None,
        date.fromisoformat(p) if p else None,
    )


def _notes(cur: duckdb.DuckDBPyConnection, cik: str) -> dict[str, CellNote]:
    return {
        m: CellNote(code=NoteCode(code), message=msg)
        for m, code, msg in cur.execute(
            "SELECT metric_id, code, message FROM metric_notes WHERE cik = ?", [cik]
        ).fetchall()
    }


def _snapshot(cur: duckdb.DuckDBPyConnection, cik: str) -> dict[str, Any]:
    c = cur.execute("SELECT * FROM metrics_snapshot WHERE cik = ?", [cik])
    row = c.fetchone()
    return {} if row is None else dict(zip([d[0] for d in c.description], row, strict=True))


def _flags(cur: duckdb.DuckDBPyConnection, cik: str) -> list[FlagOut]:
    severity = {f: FlagSeverity(c["severity"]) for f, c in load_thresholds()["flags"].items()}
    rows = cur.execute(
        "SELECT flag_id, question, evidence FROM flags WHERE cik = ? ORDER BY flag_id", [cik]
    ).fetchall()
    return [
        FlagOut(flag_id=FlagId(f), severity=severity[f], question=q, evidence=json.loads(ev))
        for f, q, ev in rows
    ]


def read_digest_inputs(
    cur: duckdb.DuckDBPyConnection,
    cik: str,
    *,
    registry: MetricRegistry,
    build_id: str,
    valuation: ValuationConfig,
    filing: FilingText | None,
    filing_null_reason: str | None,
) -> DigestInputs:
    """Everything the digest needs for one company, from one build cursor."""
    company = _company(cur, cik)
    as_of_f, as_of_p = _as_of(cur)
    fin = Financials(_fin_rows(cur, cik))
    snap = _snapshot(cur, cik)
    notes = _notes(cur, cik)
    price_date: date | None = snap.get("as_of_prices") or as_of_p

    line_items: dict[tuple[str, Basis], LineValue] = {}
    for item, basis, _ in LINE_ITEMS:
        r = fin.latest(item, basis.value)
        if r is None:
            continue
        current = fin.current_end(basis.value, SHOWN[basis])
        if current is not None and r.period_end < current:
            # Stopped being reported: never show an old period's value as today's.
            line_items[(item, basis)] = LineValue(
                None, Source(current, None, None), last_reported=r.period_end
            )
            continue
        line_items[(item, basis)] = LineValue(
            r.value, Source(r.period_end, r.accn, r.filed), r.tag, r.derived
        )

    metrics: dict[str, MetricCell] = {}
    for d in registry:
        if not registry.is_live(d.id):
            continue
        raw = snap.get(d.id)
        metrics[d.id] = MetricCell(
            value=raw if raw is None or isinstance(raw, bool) else float(raw),
            note=notes.get(d.id),
            source=metric_source(fin, registry, d.id, price_date),
        )

    history: dict[str, list[HistoryValue]] = {}
    for mid, end, value in cur.execute(
        "SELECT metric_id, period_end, value FROM metric_history"
        " WHERE cik = ? AND basis = 'fy' ORDER BY metric_id, period_end",
        [cik],
    ).fetchall():
        items, _ = expand_inputs(registry, mid)
        history.setdefault(mid, []).append(HistoryValue(end, value, fin.fy_source(items, end)))

    comps, comps_reason = None, None
    try:
        comps = build_comps(cur, cik, valuation.peers, registry, build_id)
    except KeyError:
        comps_reason = "no metrics for this company in the build"

    dcf, dcf_reason = None, None
    try:
        dcf = build_dcf(
            cur,
            cik,
            assumptions=defaults(valuation.dcf),
            set_by=AssumptionSetter.DEFAULT,
            cfg=valuation.dcf,
            build_id=build_id,
        )
    except (KeyError, AssumptionError) as exc:
        dcf_reason = f"no DCF: {exc}"

    last = max(
        (r for r in fin.rows if r.basis in ("mrq", "q") and r.item != "shares_outstanding"),
        key=lambda r: (r.period_end, r.filed or date.min),
        default=None,
    )
    nf, nf_reason = next_filing(
        last_period_end=last.period_end if last else None,
        last_accession=last.accn if last else None,
        last_filed=last.filed if last else None,
        fiscal_year_end=company.fiscal_year_end,
        filer_category=company.filer_category,
        is_foreign_filer=company.is_foreign_filer,
        as_of=as_of_f.date() if as_of_f else None,
        recent_period_ends=sorted(
            {
                r.period_end
                for r in fin.rows
                if r.basis in ("mrq", "q") and r.item != "shares_outstanding"
            }
        ),
    )

    return DigestInputs(
        build_id=build_id,
        as_of_fundamentals=as_of_f,
        as_of_prices=as_of_p,
        company=company,
        registry=registry,
        line_items=line_items,
        metrics=metrics,
        history=history,
        flags=_flags(cur, cik),
        comps=comps,
        comps_null_reason=comps_reason,
        dcf=dcf,
        dcf_null_reason=dcf_reason,
        filing=filing,
        filing_null_reason=None if filing is not None else filing_null_reason,
        next_filing=nf,
        next_filing_null_reason=nf_reason,
        metric_sources=lambda key, ev: evidence_source(fin, registry, key, ev, price_date),
    )
