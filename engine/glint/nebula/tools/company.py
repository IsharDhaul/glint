"""The company tools: find a company, its metrics, a metric's history and inputs, the metric
catalog, the normalized financials and prices (docs/nebula/CHAT.md §4).

They read what the company routes read (`companies`, `metrics_snapshot`, `metric_notes`,
`metric_history`, `financials`, `price_stats`, `prices_daily`, `flags`), with their own SQL: the
routes' readers are private to their module. Explaining a metric recomputes the company with the
metrics stage's own functions (`metrics.trace.recompute`, `metrics.explain.explain`), as the
explain route does.
"""

from datetime import date
from typing import Any, Literal, cast

from pydantic import Field

from glint.contracts.api import CellNote
from glint.contracts.enums import (
    NON_NULL_NOTE_CODES,
    Basis,
    Category,
    ChatFigureSource,
    NoteCode,
    Unit,
)
from glint.contracts.metrics import MetricDefinition, MetricRegistry
from glint.llm import format as fmt
from glint.metrics.explain import InputLine, explain
from glint.metrics.params import load_params
from glint.metrics.trace import recompute, same_value
from glint.nebula.tools.base import (
    BASIS_WORDS,
    Printer,
    Tool,
    ToolContext,
    ToolInput,
    ToolOutput,
    count_words,
    failed,
    null_text,
    possessive,
    unknown_ticker,
)
from glint.research.read import Financials, FinRow, expand_inputs, metric_source

CategoryName = Literal[
    "size_liquidity",
    "valuation",
    "profitability",
    "growth",
    "balance_sheet",
    "efficiency",
    "quality",
    "price_momentum",
    "data_quality",
]

MAX_PERIODS = 12
"""The most periods `financials` prints in one call. Plumbing: it bounds a result's length."""
MONTH_ENDS = 12
"""How many month-end closes `prices` prints. Plumbing."""


# --- shared readers ------------------------------------------------------------------------------


def format_line(value: float, unit: str | None) -> str:
    """A line item as the page shows it, by the unit the financials row carries: dollars,
    a per-share amount, a share count, or another currency with its code."""
    if unit is None:
        return fmt.format_value(Unit.TEXT, value)
    if unit == "USD":
        return fmt.format_usd(value)
    if unit == "USD/shares":
        return fmt.format_price(value)
    if unit == "shares":
        return fmt.format_count(value)
    code, _, per = unit.partition("/")
    if per == "shares":
        return f"{code} {fmt.format_price(value).replace('$', '')}"
    return f"{code} {fmt.format_usd(value).replace('$', '')}"


def metric_text(d: MetricDefinition, value: float | bool | None, note: CellNote | None) -> str:
    if value is None:
        return null_text(note)
    return fmt.format_metric(d.id, d.unit, value)


def _financials(ctx: ToolContext, cik: str) -> Financials:
    rows = (
        ctx.build.cursor()
        .execute(
            "SELECT line_item, basis, period_end, value, source_tag, source_accn, filed, derived,"
            " first_filed_date FROM financials WHERE cik = ? ORDER BY period_end",
            [cik],
        )
        .fetchall()
    )
    return Financials([FinRow(*r) for r in rows])


def _notes(ctx: ToolContext, cik: str) -> dict[str, CellNote]:
    rows = (
        ctx.build.cursor()
        .execute("SELECT metric_id, code, message FROM metric_notes WHERE cik = ?", [cik])
        .fetchall()
    )
    return {str(m): CellNote(code=NoteCode(code), message=str(msg)) for m, code, msg in rows}


def _snapshot(ctx: ToolContext, cik: str) -> dict[str, Any] | None:
    cur = ctx.build.cursor().execute("SELECT * FROM metrics_snapshot WHERE cik = ?", [cik])
    row = cur.fetchone()
    if row is None:
        return None
    return dict(zip([d[0] for d in cur.description], row, strict=True))


def _value(raw: object) -> float | bool | None:
    if raw is None or isinstance(raw, bool):
        return raw
    return float(cast(float, raw))


def _price_date(ctx: ToolContext) -> date | None:
    stamp = ctx.build.meta.get("as_of_prices")
    return date.fromisoformat(stamp[:10]) if stamp else None


def _header(ctx: ToolContext, cik: str) -> dict[str, Any]:
    cur = ctx.build.cursor().execute(
        "SELECT name, display_name, primary_ticker, exchange, sector, sic_description, kind,"
        " is_foreign_filer, is_reit, has_facts, taxonomy, fiscal_year_end, reporting_currency,"
        " last_annual_date, last_quarterly_date FROM companies WHERE cik = ?",
        [cik],
    )
    row = cur.fetchone()
    assert row is not None  # the index was built from this table
    return dict(zip([d[0] for d in cur.description], row, strict=True))


def comparability(h: dict[str, Any]) -> list[str]:
    """What makes this company's figures hard to set beside another's, in words (principle 7)."""
    out: list[str] = []
    if h["taxonomy"] == "ifrs-full":
        out.append("reports under IFRS, not US GAAP")
    currency = h["reporting_currency"]
    if currency and currency != "USD":
        out.append(f"reports in {currency}, not US dollars")
    if h["is_foreign_filer"]:
        out.append("a foreign filer: price-based metrics may not be meaningful")
    if h["is_reit"]:
        out.append("a real estate investment trust: margins and leverage read differently")
    return out


# --- find_company --------------------------------------------------------------------------------


class FindCompanyInput(ToolInput):
    query: str = Field(description="A company name, part of one, or a ticker, e.g. Adobe")


def find_company(ctx: ToolContext, i: FindCompanyInput) -> ToolOutput:
    query = i.query.strip()
    if not query:
        return failed("Nothing to look up: give a company name or a ticker.")
    hits = ctx.index.search(query)
    if not hits:
        return ToolOutput(
            text=f"No company in this build matches {query!r}. It may be outside the build's "
            "universe (build_meta says what is left out), or spelled differently.",
            summary="no match",
            view={"query": query, "results": []},
        )
    lines = [f"Companies matching {query!r}, best match first:"]
    for h in hits:
        exchange = h.exchange.value if h.exchange else "no exchange recorded"
        lines.append(
            f"- {h.ticker}: {h.name}; sector {h.sector.value}; {exchange}; kind {h.kind.value}"
        )
    return ToolOutput(
        text="\n".join(lines),
        summary=count_words(len(hits), "match", "matches"),
        view={"query": query, "results": [h.model_dump(mode="json") for h in hits]},
    )


# --- company_snapshot ----------------------------------------------------------------------------


class CompanySnapshotInput(ToolInput):
    ticker: str = Field(description="The company's ticker, e.g. ADBE")
    categories: list[CategoryName] = Field(
        description="Which groups of metrics to print. Name only the ones the question needs; "
        "an empty list prints every live metric, which is long"
    )


def company_snapshot(ctx: ToolContext, i: CompanySnapshotInput) -> ToolOutput:
    found = ctx.company(i.ticker)
    if found is None:
        return unknown_ticker(i.ticker)
    entry, ticker = found
    h = _header(ctx, entry.cik)
    registry = ctx.build.registry
    wanted = {Category(c) for c in i.categories}
    p = Printer(ctx.ids)
    name = h["display_name"] or h["name"]
    p.line(f"{name} ({ticker}); sector {h['sector']}; {h['exchange'] or 'no exchange recorded'}.")
    if h["sic_description"]:
        p.line(f"Industry (SIC): {h['sic_description']}.")
    p.line(
        f"Fiscal year ends {fmt.format_fiscal_year_end(h['fiscal_year_end'])}. "
        f"Latest annual report dated {fmt.format_date(_iso(h['last_annual_date']))}; "
        f"latest quarterly report dated {fmt.format_date(_iso(h['last_quarterly_date']))}."
    )
    for caveat in comparability(h):
        p.line(f"Comparability: {caveat}.")
    if not h["has_facts"]:
        p.line("This company has tickers but no XBRL financial facts: its metrics are missing.")
    row = _snapshot(ctx, entry.cik)
    if row is None:
        p.line("The build holds no metrics for this company.")
        return p.output("no metrics")
    if row.get("is_stale"):
        p.line("Stale: its latest annual report is older than the build's freshness limit.")
    notes = _notes(ctx, entry.cik)
    fin = _financials(ctx, entry.cik)
    price_date = _price_date(ctx)
    last_category: Category | None = None
    for d in registry.live():
        if wanted and d.category not in wanted:
            continue
        if d.category is not last_category:
            last_category = d.category
            p.line()
            p.line(f"{d.category.value.replace('_', ' ').capitalize()}:")
        value = _value(row.get(d.id))
        note = notes.get(d.id)
        src = metric_source(fin, registry, d.id, price_date)
        p.add(
            d.name,
            metric_text(d, value, note),
            value=value,
            unit=d.unit,
            source=ChatFigureSource.METRIC,
            ticker=ticker,
            metric_id=d.id,
            basis=d.basis,
            period_end=src.period_end,
            accession=src.accession,
            note=note if value is None or (note and note.code in NON_NULL_NOTE_CODES) else None,
            extra=f"metric id {d.id}",
        )
    flags = (
        ctx.build.cursor()
        .execute("SELECT flag_id, question FROM flags WHERE cik = ? ORDER BY flag_id", [entry.cik])
        .fetchall()
    )
    if flags:
        p.line()
        p.line("Questions the build raises about this company (flags):")
        for flag_id, question in flags:
            p.line(f"- {flag_id}: {question}")
    p.line()
    p.line(
        "Formulas and inputs: explain_metric. Each metric's history: metric_history. A figure's "
        "accession is the filing filed last for the latest period its inputs cover."
    )
    return p.output(
        count_words(len(p.figures), "figure"),
        view={"ticker": ticker, "name": name, "sector": h["sector"]},
    )


def _iso(day: object) -> str | None:
    return day.isoformat() if isinstance(day, date) else None


# --- metric_history ------------------------------------------------------------------------------


class MetricHistoryInput(ToolInput):
    ticker: str = Field(description="The company's ticker, e.g. ADBE")
    metric: str = Field(description="A metric id from the catalog, e.g. operating_margin")


def _unknown_metric(metric: str) -> ToolOutput:
    return failed(
        f"No metric with id {metric!r}. metric_catalog lists the ids; company_snapshot prints "
        "each metric's id beside its value."
    )


def _source_at(fin: Financials, items: set[str], basis: str, end: date) -> str | None:
    """The accession filed last among the rows a metric reads at one period end."""
    at = [r for r in fin.at(items, basis, end) if r.accn]
    if not at:
        return None
    return max(at, key=lambda r: (r.filed or date.min, r.accn or "")).accn


def metric_history(ctx: ToolContext, i: MetricHistoryInput) -> ToolOutput:
    found = ctx.company(i.ticker)
    if found is None:
        return unknown_ticker(i.ticker)
    entry, ticker = found
    registry = ctx.build.registry
    d = registry.get(i.metric.strip())
    if d is None or not registry.is_live(d.id):
        return _unknown_metric(i.metric)
    rows = (
        ctx.build.cursor()
        .execute(
            "SELECT basis, period_end, value FROM metric_history WHERE cik = ? AND metric_id = ?"
            " ORDER BY basis, period_end",
            [entry.cik, d.id],
        )
        .fetchall()
    )
    p = Printer(ctx.ids)
    p.line(f"{d.name} ({d.id}) for {ticker}, oldest first. Formula: {d.definition}")
    if not rows:
        p.line("The build holds no history for this metric and company.")
        return p.output("no history")
    fin = _financials(ctx, entry.cik)
    items, _ = expand_inputs(registry, d.id)
    counts = {"fy": 0, "ttm": 0}
    for basis, period_end, raw in rows:
        counts[str(basis)] = counts.get(str(basis), 0) + 1
        value = None if raw is None else float(raw)
        p.add(
            d.name,
            null_text(None) if value is None else fmt.format_metric(d.id, d.unit, value),
            value=value,
            unit=d.unit,
            source=ChatFigureSource.METRIC,
            ticker=ticker,
            metric_id=d.id,
            basis=Basis(basis),
            period_end=period_end,
            accession=_source_at(fin, items, str(basis), period_end) if items else None,
            note=None
            if value is not None
            else CellNote(
                code=NoteCode.MISSING_INPUT, message="No value is stored for this period"
            ),
        )
    parts = [count_words(counts["fy"], "fiscal year")] if counts["fy"] else []
    if counts["ttm"]:
        parts.append(count_words(counts["ttm"], "trailing-twelve-month point"))
    return p.output(", ".join(parts), view={"ticker": ticker, "metric": d.id})


# --- explain_metric ------------------------------------------------------------------------------


class ExplainMetricInput(ToolInput):
    ticker: str = Field(description="The company's ticker, e.g. ADBE")
    metric: str = Field(description="A metric id from the catalog, e.g. roic")


_INPUT_SOURCE = {
    "filing": ChatFigureSource.LINE_ITEM,
    "average": ChatFigureSource.LINE_ITEM,
    "price": ChatFigureSource.PRICE,
    "metric": ChatFigureSource.METRIC,
}


def _input_text(ln: InputLine, registry: MetricRegistry) -> tuple[str, float | bool | None, str]:
    """(the input as printed, its value, its unit) for one line of a metric's trace."""
    raw: object = ln.value
    if raw is None:
        note = (
            CellNote(code=NoteCode(ln.note_code), message=ln.note or "") if ln.note_code else None
        )
        return null_text(note), None, ln.unit or ""
    if isinstance(raw, bool):
        return fmt.format_bool(raw), raw, ln.unit or ""
    if isinstance(raw, date):
        return raw.isoformat(), None, ln.unit or ""  # the caller keeps the date as its value
    value = float(cast(float, raw))
    if ln.kind == "metric" and ln.metric_id and (d := registry.get(ln.metric_id)) is not None:
        return fmt.format_metric(d.id, d.unit, value), value, d.unit.value
    if ln.kind == "price":
        return fmt.format_price(value), value, ln.unit or "USD/shares"
    return format_line(value, ln.unit), value, ln.unit or ""


def explain_metric(ctx: ToolContext, i: ExplainMetricInput) -> ToolOutput:
    found = ctx.company(i.ticker)
    if found is None:
        return unknown_ticker(i.ticker)
    entry, ticker = found
    registry = ctx.build.registry
    d = registry.get(i.metric.strip())
    if d is None or not registry.is_live(d.id):
        return _unknown_metric(i.metric)
    row = _snapshot(ctx, entry.cik)
    if row is None:
        return failed(f"The build holds no metrics for {ticker}.")
    stored = _value(row.get(d.id))
    note = _notes(ctx, entry.cik).get(d.id)
    src = metric_source(_financials(ctx, entry.cik), registry, d.id, _price_date(ctx))
    p = Printer(ctx.ids)
    p.line(f"{d.name} ({d.id}) for {ticker}.")
    p.line(f"Formula: {d.definition}")
    p.line(f"Period basis: {BASIS_WORDS[d.basis]}. Reads: {', '.join(d.inputs)}.")
    if d.tells_you:
        p.line(f"What it tells you: {d.tells_you}")
    if d.misleads:
        p.line(f"When it misleads: {d.misleads}")
    p.line()
    p.add(
        f"{d.name}, the value the build stores",
        metric_text(d, stored, note),
        value=stored,
        unit=d.unit,
        source=ChatFigureSource.METRIC,
        ticker=ticker,
        metric_id=d.id,
        basis=d.basis,
        period_end=src.period_end,
        accession=src.accession,
        note=note if stored is None or (note and note.code in NON_NULL_NOTE_CODES) else None,
    )
    p.line()
    if ctx.build.synthetic:
        p.line("Inputs: none to show. A synthetic build has no filings to trace.")
        return p.output("the formula; no inputs to trace", view={"ticker": ticker, "metric": d.id})
    params = load_params()
    try:
        out = recompute(ctx.build.cursor(), ctx.paths, entry.cik, registry, params)
        _, lines, recomputed, _, _ = explain(d.id, out.frame, out.fin, registry, params)
    except FileNotFoundError:
        p.line(
            "Inputs: can't be shown. The raw files this build was made from are gone, so the "
            "metric can't be recomputed."
        )
        return p.output("the formula; inputs unavailable", view={"ticker": ticker, "metric": d.id})
    except KeyError:
        p.line("Inputs: can't be shown. This metric has no computation to trace.")
        return p.output("the formula; inputs unavailable", view={"ticker": ticker, "metric": d.id})
    if not same_value(stored, recomputed):
        p.line(
            "Inputs: can't be shown. The raw files have changed since this build, so a "
            "recomputation no longer gives the stored value."
        )
        return p.output("the formula; inputs unavailable", view={"ticker": ticker, "metric": d.id})
    p.line("Inputs, as the computation read them:")
    for ln in lines:
        text, value, unit = _input_text(ln, registry)
        shown: float | bool | str | None = value
        if isinstance(ln.value, date):
            shown = text  # a date input is a value, not a missing one
        input_note = (
            CellNote(code=NoteCode(ln.note_code), message=ln.note or "")
            if ln.value is None and ln.note_code
            else None
        )
        extras = [ln.source] if ln.kind != "filing" else []
        if ln.derived:
            extras.append("derived from other line items")
        if ln.value is not None and ln.note:
            extras.append(ln.note)
        p.add(
            ln.label,
            text,
            value=shown,
            unit=unit or None,
            source=_INPUT_SOURCE[ln.kind],
            ticker=ticker,
            metric_id=ln.metric_id,
            line_item=ln.line_item,
            basis=Basis(ln.basis) if ln.basis else None,
            period_end=ln.period_end,
            tag=ln.tag,
            accession=ln.accession,
            note=input_note,
            extra="; ".join(extras),
        )
    return p.output(
        f"the formula and {count_words(len(lines), 'input')}",
        view={"ticker": ticker, "metric": d.id},
    )


# --- metric_catalog ------------------------------------------------------------------------------


class MetricCatalogInput(ToolInput):
    category: CategoryName | Literal["all"] = Field(
        description="One group of metrics, or all of them (long)"
    )


def metric_catalog(ctx: ToolContext, i: MetricCatalogInput) -> ToolOutput:
    live = ctx.build.registry.live()
    chosen = [d for d in live if i.category in ("all", d.category.value)]
    lines = [
        "Glint's metrics. Each line: id, name, unit, period basis, which way is better, then "
        "the formula in words."
    ]
    for d in chosen:
        lines.append(
            f"- {d.id}: {d.name}; unit {d.unit.value}; {BASIS_WORDS[d.basis]}; "
            f"better {d.better.value}. {d.definition}"
        )
    return ToolOutput(
        text="\n".join(lines),
        summary=count_words(len(chosen), "metric"),
        view={"category": i.category, "metrics": [d.id for d in chosen]},
    )


# --- financials ----------------------------------------------------------------------------------


class FinancialsInput(ToolInput):
    ticker: str = Field(description="The company's ticker, e.g. ADBE")
    basis: Literal["fy", "q", "ttm", "mrq"] = Field(
        description="fy: fiscal years. q: single quarters. ttm: trailing twelve months (flows). "
        "mrq: the balance sheet at the most recent quarter ends"
    )
    line_items: list[str] = Field(
        description="Line items to print, e.g. revenue, operating_income, sbc. An empty list "
        "prints every line item the company has on this basis"
    )
    periods: int = Field(description="How many of the latest periods to print, one to twelve")


def financials(ctx: ToolContext, i: FinancialsInput) -> ToolOutput:
    found = ctx.company(i.ticker)
    if found is None:
        return unknown_ticker(i.ticker)
    entry, ticker = found
    rows = (
        ctx.build.cursor()
        .execute(
            "SELECT line_item, period_end, period_start, value, unit, source_tag, source_accn,"
            " filed, first_filed_value, first_filed_date, derived FROM financials"
            " WHERE cik = ? AND basis = ? ORDER BY period_end DESC, line_item",
            [entry.cik, i.basis],
        )
        .fetchall()
    )
    if not rows:
        return failed(f"The build holds no {BASIS_WORDS[Basis(i.basis)]} financials for {ticker}.")
    have = sorted({str(r[0]) for r in rows})
    asked = [x.strip() for x in i.line_items if x.strip()]
    unknown = [x for x in asked if x not in have]
    wanted = set(asked) - set(unknown) if asked else set(have)
    if asked and not wanted:
        return failed(
            f"{ticker} has none of those line items on this basis. It has: {', '.join(have)}."
        )
    ends = sorted({r[1] for r in rows if r[0] in wanted}, reverse=True)
    keep = set(ends[: max(1, min(i.periods, MAX_PERIODS))])
    p = Printer(ctx.ids)
    p.line(
        f"{possessive(ticker)} normalized financials, {BASIS_WORDS[Basis(i.basis)]}, newest "
        "first. Each line is one XBRL fact, or a value derived from several."
    )
    if unknown:
        p.line(f"Not reported on this basis: {', '.join(unknown)}. It has: {', '.join(have)}.")
    last_end: date | None = None
    for item, end, start, value, unit, tag, accn, filed, first_value, first_date, derived in rows:
        if item not in wanted or end not in keep:
            continue
        if end != last_end:
            last_end = end
            span = f"{start.isoformat()} to {end.isoformat()}" if start else end.isoformat()
            p.line()
            p.line(f"Period {span}:")
        extras: list[str] = []
        if filed:
            extras.append(f"filed {filed.isoformat()}")
        if derived:
            extras.append("derived from other line items")
        if first_value is not None and first_value != value and first_date:
            extras.append(
                f"restated: first filed as {format_line(float(first_value), unit)} on "
                f"{first_date.isoformat()}"
            )
        p.add(
            str(item),
            format_line(float(value), unit),
            value=float(value),
            unit=unit,
            source=ChatFigureSource.LINE_ITEM,
            ticker=ticker,
            line_item=str(item),
            basis=Basis(i.basis),
            period_end=end,
            tag=tag,
            accession=accn,
            extra="; ".join(extras),
        )
    return p.output(
        f"{count_words(len(p.figures), 'figure')} over {count_words(len(keep), 'period')}",
        view={"ticker": ticker, "basis": i.basis, "line_items": sorted(wanted)},
    )


# --- prices --------------------------------------------------------------------------------------


class PricesInput(ToolInput):
    ticker: str = Field(description="The company's ticker, e.g. ADBE")


def prices(ctx: ToolContext, i: PricesInput) -> ToolOutput:
    found = ctx.company(i.ticker)
    if found is None:
        return unknown_ticker(i.ticker)
    entry, ticker = found
    cur = ctx.build.cursor()
    last = cur.execute(
        "SELECT date, close, count(*) OVER () FROM prices_daily WHERE ticker = ?"
        " ORDER BY date DESC LIMIT 1",
        [ticker],
    ).fetchone()
    if last is None:
        return failed(f"The build holds no prices for {ticker}.")
    as_of: date = last[0]
    p = Printer(ctx.ids)
    p.line(
        f"{possessive(ticker)} prices: end-of-day closes, market data (tier 2), not adjusted "
        "for dividends. These are price returns, not total returns."
    )
    p.add(
        "Latest close",
        fmt.format_price(float(last[1])),
        value=float(last[1]),
        unit="USD/shares",
        source=ChatFigureSource.PRICE,
        ticker=ticker,
        basis=Basis.DAILY,
        period_end=as_of,
    )
    p.line(f"Sessions of history in the build: {fmt.format_count(int(last[2]))}.")
    row = _snapshot(ctx, entry.cik) or {}
    notes = _notes(ctx, entry.cik)
    registry = ctx.build.registry
    momentum = [d for d in registry.live() if d.category is Category.PRICE_MOMENTUM]
    liquidity = registry.get("avg_dollar_volume_3m")
    for d in [*momentum, *([liquidity] if liquidity is not None else [])]:
        value = _value(row.get(d.id))
        note = notes.get(d.id)
        p.add(
            d.name,
            metric_text(d, value, note),
            value=value,
            unit=d.unit,
            source=ChatFigureSource.PRICE,
            ticker=ticker,
            metric_id=d.id,
            basis=d.basis,
            period_end=_price_date(ctx),
            note=note if value is None else None,
            extra=f"metric id {d.id}",
        )
    month_ends = cur.execute(
        "SELECT date, close FROM (SELECT date, close, row_number() OVER (PARTITION BY"
        " date_trunc('month', date) ORDER BY date DESC) AS n FROM prices_daily WHERE ticker = ?)"
        " WHERE n = 1 ORDER BY date DESC LIMIT ?",
        [ticker, MONTH_ENDS],
    ).fetchall()
    p.line()
    p.line("Close at the last session of each month, oldest first (not adjusted for splits):")
    for day, value in reversed(month_ends):
        p.add(
            "Close",
            fmt.format_price(float(value)),
            value=float(value),
            unit="USD/shares",
            source=ChatFigureSource.PRICE,
            ticker=ticker,
            basis=Basis.DAILY,
            period_end=day,
        )
    splits = cur.execute(
        "SELECT execution_date, split_from, split_to FROM price_splits WHERE ticker = ?"
        " ORDER BY execution_date",
        [ticker],
    ).fetchall()
    for day, split_from, split_to in splits:
        p.line(
            f"Split on {day.isoformat()}: {fmt.format_value(Unit.TEXT, float(split_to))} new "
            f"shares for every {fmt.format_value(Unit.TEXT, float(split_from))} held."
        )
    return p.output(
        f"{count_words(len(p.figures), 'figure')} as of {as_of.isoformat()}",
        view={"ticker": ticker, "as_of": as_of.isoformat()},
    )


# --- the tools -----------------------------------------------------------------------------------

TOOLS: tuple[Tool, ...] = (
    Tool(
        "find_company",
        "Look a company up by name or ticker. Call this first whenever the person names a "
        "company without its ticker, and never guess a ticker. Returns the matching companies "
        "with ticker, name, sector, exchange and kind, best match first.",
        FindCompanyInput,
        find_company,
        lambda i: f"Looking up “{i.query}”",
    ),
    Tool(
        "company_snapshot",
        "A company's current metrics as the build stores them, grouped by category, each with "
        "its metric id, period basis and the filing it rests on, plus the company's sector, "
        "fiscal year end, comparability caveats and any questions the build raises about it. "
        "The starting point for most questions about one company. A missing metric is printed "
        "as — or n/m with its reason.",
        CompanySnapshotInput,
        company_snapshot,
        lambda i: f"Reading {possessive(i.ticker.upper())} metrics",
    ),
    Tool(
        "metric_history",
        "One metric for one company over time: its fiscal-year values, then its "
        "trailing-twelve-month values, oldest first, with the metric's formula. Use it for any "
        "question about how something has moved. Takes the metric id.",
        MetricHistoryInput,
        metric_history,
        lambda i: f"Reading {possessive(i.ticker.upper())} {i.metric.replace('_', ' ')} history",
    ),
    Tool(
        "explain_metric",
        "How one metric was computed for one company: its formula in words, its period basis, "
        "and every input the computation read, each with its value, period, XBRL tag and filing "
        "accession. Use it when the person asks how a number is computed or where it comes "
        "from, or before leaning on a metric whose definition matters. Slower than the other "
        "tools: it recomputes the company from the raw files.",
        ExplainMetricInput,
        explain_metric,
        lambda i: (
            f"Tracing {possessive(i.ticker.upper())} {i.metric.replace('_', ' ')} to its inputs"
        ),
    ),
    Tool(
        "metric_catalog",
        "The metrics Glint computes: each one's id, name, unit, period basis, which way is "
        "better and its formula in words. Use it to find a metric id, or to check what a metric "
        "means before using it. Ask for one category unless you need them all.",
        MetricCatalogInput,
        metric_catalog,
        lambda i: "Reading the metric catalog",
    ),
    Tool(
        "financials",
        "Lines of a company's normalized financial statements, straight from its XBRL filings: "
        "each value with its period, XBRL tag, accession and filing date, and a note when it "
        "was derived or later restated. Use it when a question needs a reported amount (revenue, "
        "operating income, stock-based compensation, buybacks, debt) and not a ratio. Line items "
        "are named in snake_case, e.g. revenue, gross_profit, operating_income, net_income, "
        "cfo, capex, fcf, sbc, buybacks, cash, total_debt, equity, diluted_shares.",
        FinancialsInput,
        financials,
        lambda i: f"Reading {possessive(i.ticker.upper())} financials",
    ),
    Tool(
        "prices",
        "A company's price data: its latest close and date, its price-momentum metrics "
        "(returns over one to twelve months, the gap to its one-year high, volatility), its "
        "average daily dollar volume, the close at each of the last twelve month ends, and any "
        "splits. End-of-day market data: there is no live price.",
        PricesInput,
        prices,
        lambda i: f"Reading {possessive(i.ticker.upper())} prices",
    ),
)
