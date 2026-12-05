"""The research digest (WT-29 step 1): one company on one build, every figure with its source.

`build_digest(inputs)` is a pure function. `read.py` gathers `DigestInputs` from the build, the
valuation module and the filing text; the page, the pitch deck and the agents all read the
`Digest` it returns, so they can't disagree.

Every number in a digest is a `Figure`. A figure with a value becomes a claim (`claims.py`): the
value, its unit, where it came from (metric, line item, price, valuation, filing text), the
period, the accession and filed date, and the build. A figure without a value carries the reason
instead ("—" missing, "n/m" not meaningful; principle 3), and has no claim.

Text the digest carries is either build text (flag questions, null reasons) or a verbatim `Quote`
from a filing with its accession, document and character offsets. Neither is written by a model.

DIGEST_VERSION is stored with every report; bump it when the shape or the figure list changes.
"""

import math
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict

from glint.contracts.api import CellNote, FlagOut
from glint.contracts.enums import (
    NOTE_DISPLAY,
    AssumptionSetter,
    Basis,
    ClaimSource,
    NoteCode,
    NoteDisplay,
    Unit,
)
from glint.contracts.metrics import MetricRegistry
from glint.contracts.valuation import CompsResponse, DcfResponse, ValuationInput
from glint.filingtext.models import Excerpt, FilingText
from glint.llm import format as fmt
from glint.research.deadlines import NextFiling

DIGEST_VERSION = "3"  # 2: stale line items null; 3: history gaps kept, evidence sourced

# --- What the digest shows, in order (a choice of view, not a threshold; decisions/WT-29.md) ----

# Line items, with the basis read: flows trailing twelve months, balances at the latest quarter.
LINE_ITEMS: tuple[tuple[str, Basis, str], ...] = (
    ("revenue", Basis.TTM, "Revenue"),
    ("gross_profit", Basis.TTM, "Gross profit"),
    ("operating_income", Basis.TTM, "Operating income"),
    ("net_income", Basis.TTM, "Net income"),
    ("cfo", Basis.TTM, "Operating cash flow"),
    ("capex", Basis.TTM, "Capital expenditure"),
    ("fcf", Basis.TTM, "Free cash flow"),
    ("sbc", Basis.TTM, "Stock-based compensation"),
    ("buybacks", Basis.TTM, "Buybacks"),
    ("dividends_paid", Basis.TTM, "Dividends paid"),
    ("cash", Basis.MRQ, "Cash"),
    ("st_investments", Basis.MRQ, "Short-term investments"),
    ("total_debt", Basis.MRQ, "Total debt"),
    ("equity", Basis.MRQ, "Shareholders' equity"),
    ("total_assets", Basis.MRQ, "Total assets"),
)

# Metrics, grouped as the report reads them.
METRIC_GROUPS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("size", ("price", "market_cap", "enterprise_value")),
    (
        "quality",
        (
            "gross_margin",
            "operating_margin",
            "fcf_margin",
            "roic",
            "roe",
            "cash_conversion",
            "sbc_to_revenue",
            "accruals_ratio",
        ),
    ),
    (
        "growth",
        (
            "revenue_growth_yoy",
            "revenue_cagr_3y",
            "eps_growth_yoy",
            "fcf_growth_yoy",
            "operating_margin_change_yoy",
            "share_count_change_yoy",
        ),
    ),
    (
        "balance_sheet",
        ("net_debt", "net_debt_to_ebitda", "interest_coverage", "current_ratio"),
    ),
    (
        "valuation",
        (
            "pe_ttm",
            "ev_ebit",
            "ev_sales",
            "p_fcf",
            "fcf_yield",
            "dividend_yield",
            "buyback_yield",
        ),
    ),
    ("price", ("return_12m", "pct_from_52w_high", "volatility_1y")),
)

# FY history: the series a reader needs to see a trend, at most HISTORY_POINTS years.
HISTORY_METRICS: tuple[str, ...] = (
    "revenue_ttm",
    "gross_margin",
    "operating_margin",
    "fcf_margin",
    "roic",
    "share_count_change_yoy",
)
HISTORY_POINTS = 5

RISK_HEADINGS = 12  # risk headings carried (level-2 first-come); the full list is on the page
PER_SHARE_KEYS = frozenset({"price", "dcf.value_per_share", "dcf.input.price"})

# --- Shapes -------------------------------------------------------------------------------------


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Figure(_Model):
    """One number with its source. `display` is exactly what the page shows (format.ts parity)."""

    key: str  # unique in the digest: "line.revenue.ttm", "metric.roic", "comps.pe_ttm.median"
    label: str
    value: float | None
    unit: Unit
    display: str  # the formatted value, or "—" / "n/m" when null
    source_kind: ClaimSource
    source_id: str  # line item, metric id, price field, valuation field, excerpt locator
    basis: Basis | None
    period_end: date | None
    accession: str | None
    filed: date | None
    note: CellNote | None = None
    choice: bool = False  # an assumption someone chose (config default, person, agent)


class Quote(_Model):
    """Verbatim filing text: `text` is the document's plain text at [start, end)."""

    accession: str
    document: str
    section: str | None
    start: int
    end: int
    text: str


class Company(_Model):
    ticker: str
    cik: str
    name: str
    display_name: str | None
    sector: str
    sic_description: str | None
    exchange: str | None
    kind: str
    fiscal_year_end: str | None  # MMDD, as filed
    filer_category: str | None
    is_foreign_filer: bool
    is_reit: bool


class FigureGroup(_Model):
    key: str
    figures: list[Figure]


class HistorySeries(_Model):
    metric_id: str
    label: str
    unit: Unit
    points: list[Figure]  # oldest first


class DigestFlag(_Model):
    flag_id: str
    severity: str
    question: str  # build text (config/thresholds.yaml), never a model's
    evidence: list[Figure]


class Peer(_Model):
    ticker: str
    display_name: str | None


class CompsView(_Model):
    peer_rule: str
    fallback: CellNote | None
    peers: list[Peer]
    metrics: list[FigureGroup]  # one group per metric: company value, median, percentile


class DcfView(_Model):
    set_by: AssumptionSetter
    assumptions: list[Figure]
    result: list[Figure]
    inputs: list[Figure]
    note: CellNote | None


class Valuation(_Model):
    comps: CompsView | None
    comps_null_reason: str | None
    dcf: DcfView | None
    dcf_null_reason: str | None


class Customer(_Model):
    sentence: Quote
    percents: list[Figure]


class ExpiryItem(_Model):
    sentence: Quote
    date_text: str  # the date phrase inside the sentence, verbatim


class FilingView(_Model):
    form: str
    accession: str
    filed: date
    report_date: date | None
    url: str
    one_liner: Quote | None
    one_liner_null_reason: str | None
    risk_headings: list[Quote]
    risk_headings_null_reason: str | None
    customers: list[Customer] | None
    expiries: list[ExpiryItem] | None
    searched_null_reason: str | None


class Catalysts(_Model):
    next_filing: Figure | None  # days from the build's fundamentals date to the deadline
    next_filing_text: str | None  # how the deadline was worked out, in words
    next_filing_null_reason: str | None
    expiries: list[ExpiryItem]  # dated items from the filing, verbatim


class Digest(_Model):
    version: str
    build_id: str
    as_of_fundamentals: datetime | None
    as_of_prices: date | None
    company: Company
    key_figures: list[FigureGroup]
    history: list[HistorySeries]
    flags: list[DigestFlag]
    valuation: Valuation
    filing: FilingView | None
    filing_null_reason: str | None
    catalysts: Catalysts

    def figures(self) -> list[Figure]:
        """Every figure in the digest, in reading order."""
        out: list[Figure] = [f for g in self.key_figures for f in g.figures]
        out += [p for s in self.history for p in s.points]
        out += [e for fl in self.flags for e in fl.evidence]
        v = self.valuation
        if v.comps is not None:
            out += [f for g in v.comps.metrics for f in g.figures]
        if v.dcf is not None:
            out += [*v.dcf.assumptions, *v.dcf.result, *v.dcf.inputs]
        if self.filing is not None and self.filing.customers:
            out += [p for c in self.filing.customers for p in c.percents]
        if self.catalysts.next_filing is not None:
            out.append(self.catalysts.next_filing)
        return out

    def quotes(self) -> list[Quote]:
        """Every verbatim filing quote in the digest."""
        f = self.filing
        if f is None:
            return []
        out = [f.one_liner] if f.one_liner is not None else []
        out += f.risk_headings
        out += [c.sentence for c in f.customers or []]
        out += [e.sentence for e in f.expiries or []]
        return out

    def accessions(self) -> list[str]:
        """Every filing the digest cites, sorted."""
        found = {f.accession for f in self.figures() if f.accession}
        if self.filing is not None:
            found.add(self.filing.accession)
        return sorted(found)

    def dates(self) -> set[date]:
        """Every date the digest states as provenance: periods, filing dates, as-of dates."""
        out: set[date] = set()
        for f in self.figures():
            out |= {d for d in (f.period_end, f.filed) if d is not None}
        if self.as_of_fundamentals is not None:
            out.add(self.as_of_fundamentals.date())
        if self.as_of_prices is not None:
            out.add(self.as_of_prices)
        if self.filing is not None:
            out.add(self.filing.filed)
            if self.filing.report_date is not None:
                out.add(self.filing.report_date)
        return out


# --- Inputs (what read.py gathers) ---------------------------------------------------------------


@dataclass(frozen=True)
class Source:
    """Where a value was filed: the latest period end for its basis, and the filing."""

    period_end: date | None
    accession: str | None
    filed: date | None


@dataclass(frozen=True)
class LineValue:
    value: float | None
    source: Source
    tag: str | None = None  # the XBRL tag, when one tag gave the value directly
    derived: bool = False
    last_reported: date | None = None  # set when the item stopped at an older period (value None)


@dataclass(frozen=True)
class MetricCell:
    value: float | bool | None
    note: CellNote | None
    source: Source


@dataclass(frozen=True)
class HistoryValue:
    period_end: date
    value: float | None
    source: Source


@dataclass(frozen=True)
class DigestInputs:
    build_id: str
    as_of_fundamentals: datetime | None
    as_of_prices: date | None
    company: Company
    registry: MetricRegistry
    line_items: dict[tuple[str, Basis], LineValue]
    metrics: dict[str, MetricCell]
    history: dict[str, list[HistoryValue]]
    flags: list[FlagOut]
    comps: CompsResponse | None
    comps_null_reason: str | None
    dcf: DcfResponse | None
    dcf_null_reason: str | None
    filing: FilingText | None
    filing_null_reason: str | None
    next_filing: NextFiling | None
    next_filing_null_reason: str | None
    metric_sources: Callable[[str, dict[str, object]], Source] = field(
        default=lambda _k, _e: Source(None, None, None)
    )  # where a flag-evidence metric was filed


# --- Pure helpers --------------------------------------------------------------------------------


def null_display(note: CellNote | None) -> str:
    """ "—" for a missing value, "n/m" for one that isn't meaningful (principle 3)."""
    if note is not None and NOTE_DISPLAY.get(note.code) is NoteDisplay.NOT_MEANINGFUL:
        return NoteDisplay.NOT_MEANINGFUL.value
    return NoteDisplay.MISSING.value


def display(key: str, unit: Unit, value: float | None, note: CellNote | None = None) -> str:
    """The page's formatting of a value (llm/format.py mirrors web/src/lib/format.ts)."""
    if value is None:
        return null_display(note)
    if key in PER_SHARE_KEYS or key.endswith(".price"):
        return fmt.format_price(value)
    if unit is Unit.SCORE and float(value).is_integer():
        return fmt.format_count(value)
    return fmt.format_value(unit, value)


def _num(v: float | bool | None) -> float | None:
    if v is None or isinstance(v, bool):
        return None
    x = float(v)
    return x if math.isfinite(x) else None


def figure(
    key: str,
    label: str,
    value: float | bool | None,
    unit: Unit,
    *,
    kind: ClaimSource,
    source_id: str,
    basis: Basis | None,
    source: Source,
    note: CellNote | None = None,
    choice: bool = False,
) -> Figure:
    v = _num(value)
    if v is None and note is None and value is not None:
        note = CellNote(code=NoteCode.MISSING_INPUT, message="not a finite number")
    return Figure(
        key=key,
        label=label,
        value=v,
        unit=unit,
        display=display(key, unit, v, note),
        source_kind=kind,
        source_id=source_id,
        basis=basis,
        period_end=source.period_end,
        accession=source.accession,
        filed=source.filed,
        note=note,
        choice=choice,
    )


def _missing(message: str) -> CellNote:
    return CellNote(code=NoteCode.MISSING_INPUT, message=message)


def _key_figures(i: DigestInputs) -> list[FigureGroup]:
    lines: list[Figure] = []
    for item, basis, label in LINE_ITEMS:
        lv = i.line_items.get((item, basis))
        if lv is not None and lv.value is not None:
            note = None
        elif lv is not None and lv.last_reported is not None:
            note = _missing(
                f"{item} isn't reported at the latest {basis.value.upper()} period; "
                f"last reported for {lv.last_reported.isoformat()}"
            )
        elif lv is not None:
            note = _missing(f"{item} is filed without a value at the latest period")
        else:
            note = _missing(f"{item} ({basis.value.upper()}) is not in this build's filings")
        src = f"financials {item} {basis.value}"
        if lv is not None and lv.tag:
            src += f" ({lv.tag})"
        elif lv is not None and lv.derived:
            src += " (derived, §4.3 rule 9)"
        lines.append(
            figure(
                f"line.{item}.{basis.value}",
                label,
                lv.value if lv else None,
                Unit.USD,
                kind=ClaimSource.LINE_ITEM,
                source_id=src,
                basis=basis,
                source=lv.source if lv else Source(None, None, None),
                note=note,
            )
        )
    groups = [FigureGroup(key="financials", figures=lines)]
    for group, ids in METRIC_GROUPS:
        figs: list[Figure] = []
        for mid in ids:
            d = i.registry.get(mid)
            if d is None:
                continue
            cell = i.metrics.get(mid) or MetricCell(
                None, _missing("not in this build"), Source(None, None, None)
            )
            kind = (
                ClaimSource.PRICE
                if d.tier.value == "price" and d.basis is Basis.DAILY
                else (ClaimSource.METRIC)
            )
            figs.append(
                figure(
                    f"metric.{mid}",
                    d.name,
                    cell.value,
                    d.unit,
                    kind=kind,
                    source_id=f"metric {mid}",
                    basis=d.basis,
                    source=cell.source,
                    note=cell.note,
                )
            )
        groups.append(FigureGroup(key=group, figures=figs))
    return groups


def _history(i: DigestInputs) -> list[HistorySeries]:
    out: list[HistorySeries] = []
    for mid in HISTORY_METRICS:
        d = i.registry.get(mid)
        # The last HISTORY_POINTS years, gaps kept: a missing year shows "—", never disappears.
        points = i.history.get(mid, [])[-HISTORY_POINTS:]
        if d is None or sum(p.value is not None for p in points) < 2:
            continue  # a trend needs two values; one value is already a key figure
        label = "Revenue" if mid == "revenue_ttm" else d.name
        out.append(
            HistorySeries(
                metric_id=mid,
                label=label,
                unit=d.unit,
                points=[
                    figure(
                        f"history.{mid}.fy.{p.period_end.isoformat()}",
                        f"{label}, FY ending {p.period_end.isoformat()}",
                        p.value,
                        d.unit,
                        kind=ClaimSource.METRIC,
                        source_id=f"metric_history {mid} fy",
                        basis=Basis.FY,
                        source=p.source,
                        note=None
                        if p.value is not None
                        else _missing("no value for this fiscal year in the build"),
                    )
                    for p in points
                ],
            )
        )
    return out


# Flag evidence that isn't a registry metric (glint/quality flags): its unit, by key.
_EVIDENCE_USD = frozenset({"value", "first_filed_value", "avg_dollar_volume_recent"})
_EVIDENCE_FRAC = frozenset(
    {"change", "market_cap_to_adv", "dso_change_yoy", "inventory_minus_revenue_growth"}
)
_EVIDENCE_COUNT = frozenset({"adv_sessions"})


def evidence_unit(key: str) -> Unit | None:
    if key in _EVIDENCE_USD or key.endswith(("_fy0", "_fy1", "_mrq")):
        return Unit.USD
    if key in _EVIDENCE_FRAC:
        return Unit.FRAC
    if key in _EVIDENCE_COUNT:
        return Unit.SCORE
    return None


def evidence_kind(key: str, is_metric: bool) -> ClaimSource:
    """A filed line item (item_fy0, a restated value), else a metric or a flag-rule ratio."""
    if is_metric:
        return ClaimSource.METRIC
    if key in ("value", "first_filed_value") or key.endswith(("_fy0", "_fy1", "_mrq")):
        return ClaimSource.LINE_ITEM
    return ClaimSource.METRIC


def _flags(i: DigestInputs) -> list[DigestFlag]:
    out: list[DigestFlag] = []
    for fl in i.flags:
        evidence: list[Figure] = []
        for k, v in fl.evidence.items():
            if isinstance(v, bool) or not isinstance(v, int | float):
                continue  # dates and yes/no evidence are in the question's words
            d = i.registry.get(k)
            unit = d.unit if d is not None else evidence_unit(k)
            if unit is None:
                continue  # a unit we can't state is a number we don't show (principle 2)
            evidence.append(
                figure(
                    f"flag.{fl.flag_id.value}.{k}",
                    k.replace("_", " "),
                    float(v),
                    unit,
                    kind=evidence_kind(k, d is not None),
                    source_id=f"flag {fl.flag_id.value} evidence {k}",
                    basis=d.basis
                    if d
                    else (
                        None if evidence_kind(k, False) is ClaimSource.LINE_ITEM else Basis.BUILD
                    ),
                    source=i.metric_sources(k, fl.evidence),
                )
            )
        out.append(
            DigestFlag(
                flag_id=fl.flag_id.value,
                severity=fl.severity.value,
                question=fl.question,
                evidence=evidence,
            )
        )
    return out


def _vin(key: str, v: ValuationInput, basis: Basis | None = None) -> Figure:
    return figure(
        key,
        v.name.replace("_", " "),
        v.value,
        v.unit,
        kind=ClaimSource.VALUATION,
        source_id=v.source,
        basis=basis,
        source=Source(v.period_end, v.accession, None),
        note=v.note,
    )


def _comps(i: DigestInputs) -> CompsView | None:
    c = i.comps
    if c is None:
        return None
    as_of = i.as_of_fundamentals.date() if i.as_of_fundamentals else None
    src = Source(as_of, None, None)
    groups: list[FigureGroup] = []
    for m in c.metrics:
        d = i.registry.get(m.metric_id)
        unit = d.unit if d else Unit.X
        name = d.name if d else m.metric_id
        figs = [
            figure(
                f"comps.{m.metric_id}.company",
                f"{name}, this company",
                m.company_value,
                unit,
                kind=ClaimSource.VALUATION,
                source_id=f"comps {m.metric_id} company",
                basis=d.basis if d else None,
                source=src,
                note=None if m.company_value is not None else m.note,
            ),
            figure(
                f"comps.{m.metric_id}.median",
                f"{name}, peer median",
                m.median,
                unit,
                kind=ClaimSource.VALUATION,
                source_id=f"comps {m.metric_id} median",
                basis=d.basis if d else None,
                source=src,
                note=None if m.median is not None else m.note or _missing("no peer values"),
            ),
            figure(
                f"comps.{m.metric_id}.percentile",
                f"{name}, percentile among peers",
                m.percentile,
                Unit.FRAC,
                kind=ClaimSource.VALUATION,
                source_id=f"comps {m.metric_id} percentile",
                basis=None,
                source=src,
                note=None
                if m.percentile is not None
                else m.note or _missing("no company value or no peers"),
            ),
        ]
        groups.append(FigureGroup(key=m.metric_id, figures=figs))
    return CompsView(
        peer_rule=c.peer_rule,
        fallback=c.fallback,
        peers=[Peer(ticker=p.ticker, display_name=p.display_name) for p in c.peers],
        metrics=groups,
    )


def _dcf(i: DigestInputs) -> DcfView | None:
    d = i.dcf
    if d is None:
        return None
    a = d.assumptions
    choice_src = Source(None, None, None)
    assumptions = [
        figure(
            "dcf.assumption.growth",
            "Growth, explicit years",
            a.growth,
            Unit.FRAC,
            kind=ClaimSource.VALUATION,
            source_id=f"dcf assumption ({d.set_by.value})",
            basis=None,
            source=choice_src,
            choice=True,
        ),
        figure(
            "dcf.assumption.discount_rate",
            "Discount rate",
            a.discount_rate,
            Unit.FRAC,
            kind=ClaimSource.VALUATION,
            source_id=f"dcf assumption ({d.set_by.value})",
            basis=None,
            source=choice_src,
            choice=True,
        ),
        figure(
            "dcf.assumption.terminal_growth",
            "Terminal growth",
            a.terminal_growth,
            Unit.FRAC,
            kind=ClaimSource.VALUATION,
            source_id=f"dcf assumption ({d.set_by.value})",
            basis=None,
            source=choice_src,
            choice=True,
        ),
    ]
    if a.years is not None:
        assumptions.append(
            figure(
                "dcf.assumption.years",
                "Explicit years",
                float(a.years),
                Unit.SCORE,
                kind=ClaimSource.VALUATION,
                source_id=f"dcf assumption ({d.set_by.value})",
                basis=None,
                source=choice_src,
                choice=True,
            )
        )
    r = d.result
    price_date = next((v.period_end for v in d.inputs if v.name == "price"), None)
    out_src = Source(price_date, None, None)
    result = [
        figure(
            "dcf.value_per_share",
            "DCF value per share",
            r.value_per_share,
            Unit.USD,
            kind=ClaimSource.VALUATION,
            source_id="dcf result",
            basis=None,
            source=out_src,
            note=None if r.value_per_share is not None else r.note,
        ),
        figure(
            "dcf.terminal_share",
            "Terminal value's share of the total",
            r.terminal_share,
            Unit.FRAC,
            kind=ClaimSource.VALUATION,
            source_id="dcf result",
            basis=None,
            source=out_src,
            note=None if r.terminal_share is not None else r.note,
        ),
        figure(
            "dcf.implied_growth",
            "Growth today's price implies (reverse DCF)",
            r.implied_growth,
            Unit.FRAC,
            kind=ClaimSource.VALUATION,
            source_id="reverse dcf result",
            basis=None,
            source=out_src,
            note=None if r.implied_growth is not None else r.note,
        ),
    ]
    inputs = [_vin(f"dcf.input.{v.name}", v) for v in d.inputs]
    return DcfView(
        set_by=d.set_by, assumptions=assumptions, result=result, inputs=inputs, note=r.note
    )


def _quote(x: Excerpt) -> Quote:
    return Quote(
        accession=x.accession,
        document=x.document,
        section=x.section,
        start=x.start,
        end=x.end,
        text=x.text,
    )


def parse_percent(text: str) -> float | None:
    """ "22%" or "22.5 percent" → 0.22 / 0.225; None when the text isn't one percentage."""
    t = text.strip().lower().removesuffix("percent").removesuffix("%").strip()
    try:
        return float(t.replace(",", "")) / 100
    except ValueError:
        return None


def _filing(i: DigestInputs) -> FilingView | None:
    ft = i.filing
    if ft is None:
        return None
    src = Source(ft.report_date, ft.accession, ft.filed)
    customers: list[Customer] | None = None
    if ft.customers is not None:
        customers = []
        for n, c in enumerate(ft.customers):
            percents: list[Figure] = []
            for m, p in enumerate(c.percents):
                value = parse_percent(p.text)
                if value is None:
                    continue
                percents.append(
                    figure(
                        f"filing.customer.{n}.{m}",
                        f"Customer share, as written: {p.text}",
                        value,
                        Unit.FRAC,
                        kind=ClaimSource.FILING_TEXT,
                        source_id=f"{p.accession}/{p.document}#{p.start}-{p.end}",
                        basis=None,
                        source=src,
                    )
                )
            customers.append(Customer(sentence=_quote(c.excerpt), percents=percents))
    level2 = [h for h in ft.risk_headings if h.level == 2] or list(ft.risk_headings)
    return FilingView(
        form=ft.form,
        accession=ft.accession,
        filed=ft.filed,
        report_date=ft.report_date,
        url=ft.url,
        one_liner=_quote(ft.one_liner) if ft.one_liner else None,
        one_liner_null_reason=ft.one_liner_null_reason,
        risk_headings=[_quote(h.excerpt) for h in level2[:RISK_HEADINGS]],
        risk_headings_null_reason=ft.risk_headings_null_reason,
        customers=customers,
        expiries=None
        if ft.expiries is None
        else [ExpiryItem(sentence=_quote(e.excerpt), date_text=e.date.text) for e in ft.expiries],
        searched_null_reason=ft.searched_null_reason,
    )


def _catalysts(i: DigestInputs, filing: FilingView | None) -> Catalysts:
    nf = i.next_filing
    expiries = list(filing.expiries or []) if filing is not None else []
    if nf is None:
        return Catalysts(
            next_filing=None,
            next_filing_text=None,
            next_filing_null_reason=i.next_filing_null_reason or "not worked out",
            expiries=expiries,
        )
    fig = figure(
        "catalyst.next_filing.days",
        f"Days to the next {nf.form} deadline",
        float(nf.days),
        Unit.DAYS,
        kind=ClaimSource.FILING_TEXT,
        source_id=f"rule: {nf.rule}",
        basis=None,
        source=Source(nf.deadline, nf.last_accession, nf.last_filed),
    )
    return Catalysts(
        next_filing=fig,
        next_filing_text=nf.describe(),
        next_filing_null_reason=None,
        expiries=expiries,
    )


def build_digest(i: DigestInputs) -> Digest:
    """The digest for one company on one build. Pure: the same inputs give the same digest."""
    filing = _filing(i)
    digest = Digest(
        version=DIGEST_VERSION,
        build_id=i.build_id,
        as_of_fundamentals=i.as_of_fundamentals,
        as_of_prices=i.as_of_prices,
        company=i.company,
        key_figures=_key_figures(i),
        history=_history(i),
        flags=_flags(i),
        valuation=Valuation(
            comps=_comps(i),
            comps_null_reason=None if i.comps is not None else i.comps_null_reason,
            dcf=_dcf(i),
            dcf_null_reason=None if i.dcf is not None else i.dcf_null_reason,
        ),
        filing=filing,
        filing_null_reason=None if filing is not None else i.filing_null_reason,
        catalysts=_catalysts(i, filing),
    )
    check_unique(f.key for f in digest.figures())
    return digest


def check_unique(keys: Iterable[str]) -> None:
    seen: set[str] = set()
    for k in keys:
        if k in seen:
            raise ValueError(f"duplicate figure key {k!r} in the digest")
        seen.add(k)


Section = Literal[
    "business", "industry", "numbers", "valuation", "bull", "bear", "risks", "catalysts"
]
