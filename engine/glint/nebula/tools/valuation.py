"""The valuation tools: a DCF on the configured defaults (with the reverse DCF), and comps.

Both call WT-25's own functions on the build, as the valuation routes' GETs do, and store
nothing. A DCF's outputs rest on assumptions somebody chose (here: the config's defaults), and
comps rest on a peer rule: those figures are marked as choices, never as what a company is worth.
"""

from functools import cache

from pydantic import Field

from glint.contracts.config import ValuationConfig, load_valuation
from glint.contracts.enums import AssumptionSetter, Basis, ChatFigureSource, Unit
from glint.contracts.valuation import ValuationInput
from glint.llm import format as fmt
from glint.nebula.tools.base import (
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
from glint.valuation.comps import build_comps
from glint.valuation.service import AssumptionError, build_dcf, defaults


@cache
def _config() -> ValuationConfig:
    return load_valuation()


class ValuationToolInput(ToolInput):
    ticker: str = Field(description="The company's ticker, e.g. ADBE")


_INPUT_LABELS = {
    "fcf_ttm": "Free cash flow",
    "net_debt": "Net debt",
    "diluted_shares": "Diluted shares",
    "price": "Share price (close)",
}


def _input(p: Printer, ticker: str, x: ValuationInput) -> None:
    if x.value is None:
        text = null_text(x.note)
    elif x.name == "price":
        text = fmt.format_price(x.value)
    elif x.name == "diluted_shares":
        text = fmt.format_count(x.value)
    else:
        text = fmt.format_value(x.unit, x.value)
    source, line_item, metric_id, basis = {
        "fcf_ttm": (ChatFigureSource.LINE_ITEM, "fcf", None, Basis.TTM),
        "diluted_shares": (ChatFigureSource.LINE_ITEM, "diluted_shares", None, None),
        "net_debt": (ChatFigureSource.METRIC, None, "net_debt", Basis.MRQ),
        "price": (ChatFigureSource.PRICE, None, None, Basis.DAILY),
    }.get(x.name, (ChatFigureSource.VALUATION, None, None, None))
    p.add(
        _INPUT_LABELS.get(x.name, x.name),
        text,
        value=x.value,
        unit="USD/shares" if x.name == "price" else x.unit,
        source=source,
        ticker=ticker,
        line_item=line_item,
        metric_id=metric_id,
        basis=basis,
        period_end=x.period_end,
        accession=x.accession,
        note=x.note,
        extra=f"source: {x.source}",
    )


def valuation(ctx: ToolContext, i: ValuationToolInput) -> ToolOutput:
    found = ctx.company(i.ticker)
    if found is None:
        return unknown_ticker(i.ticker)
    entry, ticker = found
    cfg = _config().dcf
    try:
        dcf = build_dcf(
            ctx.build.cursor(),
            entry.cik,
            assumptions=defaults(cfg),
            set_by=AssumptionSetter.DEFAULT,
            cfg=cfg,
            build_id=ctx.build.build_id,
        )
    except KeyError:
        return failed(f"The build holds no valuation inputs for {ticker}.")
    except (AssumptionError, ValueError) as exc:
        return failed(f"No DCF for {ticker}: {exc}")
    p = Printer(ctx.ids)
    a, r = dcf.assumptions, dcf.result
    years = a.years if a.years is not None else cfg.explicit_years
    p.line(
        f"{possessive(ticker)} discounted cash flow on Glint's configured default assumptions. "
        "Nobody chose these for this company: they are the config's defaults, a choice and not "
        "a fact. Describe every output as what follows under those assumptions, never as what "
        "the company is worth."
    )
    p.line()

    def assumption(label: str, value: float) -> None:
        p.add(
            label,
            fmt.format_frac(value),
            value=value,
            unit=Unit.FRAC,
            source=ChatFigureSource.VALUATION,
            ticker=ticker,
            choice=True,
        )

    p.line("Reverse DCF first: the expectations the price holds.")
    p.add(
        "Growth in free cash flow that today's price implies",
        null_text(r.note) if r.implied_growth is None else fmt.format_frac(r.implied_growth),
        value=r.implied_growth,
        unit=Unit.FRAC,
        source=ChatFigureSource.VALUATION,
        ticker=ticker,
        note=r.note if r.implied_growth is None else None,
        choice=True,
        extra=f"a year, for {years} years, at the discount rate and terminal growth below",
    )
    p.line()
    p.line("Assumptions (config defaults):")
    assumption("Growth in free cash flow a year", a.growth)
    assumption("Discount rate", a.discount_rate)
    assumption("Terminal growth", a.terminal_growth)
    p.line(f"Explicit years: {years}.")
    p.line()
    p.line("Under those assumptions:")
    p.add(
        "DCF value per share",
        null_text(r.note) if r.value_per_share is None else fmt.format_price(r.value_per_share),
        value=r.value_per_share,
        unit="USD/shares",
        source=ChatFigureSource.VALUATION,
        ticker=ticker,
        note=r.note if r.value_per_share is None else None,
        choice=True,
    )
    p.add(
        "Share of that value that is terminal value",
        null_text(r.note) if r.terminal_share is None else fmt.format_frac(r.terminal_share),
        value=r.terminal_share,
        unit=Unit.FRAC,
        source=ChatFigureSource.VALUATION,
        ticker=ticker,
        note=r.note if r.terminal_share is None else None,
        choice=True,
    )
    p.line()
    p.line("Inputs, each with its source:")
    for x in dcf.inputs:
        _input(p, ticker, x)
    return p.output(
        count_words(len(p.figures), "figure"),
        view={"ticker": ticker, "href": f"/research/{ticker}#valuation"},
    )


def comps(ctx: ToolContext, i: ValuationToolInput) -> ToolOutput:
    found = ctx.company(i.ticker)
    if found is None:
        return unknown_ticker(i.ticker)
    entry, ticker = found
    registry = ctx.build.registry
    try:
        got = build_comps(
            ctx.build.cursor(), entry.cik, _config().peers, registry, ctx.build.build_id
        )
    except KeyError:
        return failed(f"{ticker} has no metrics in this build, so it has no comparable set.")
    except ValueError as exc:
        return failed(f"No comparable companies for {ticker}: {exc}")
    p = Printer(ctx.ids)
    p.line(f"{ticker} against comparable companies. How peers were chosen: {got.peer_rule}")
    p.line("The peer set is a rule's choice, not a fact: a different rule gives different medians.")
    if got.fallback is not None:
        p.line(f"Note: {got.fallback.message}")
    p.line(
        f"Peers ({fmt.format_count(len(got.peers))}): "
        + ", ".join(
            f"{x.ticker} ({x.display_name})" if x.display_name else x.ticker for x in got.peers
        )
        + "."
    )
    p.line()
    for m in got.metrics:
        d = registry.get(m.metric_id)
        if d is None:
            continue
        p.line(f"{d.name} ({d.id}), among {count_words(m.peer_count, 'peer')}:")
        p.add(
            f"{ticker} {d.name}",
            null_text(m.note)
            if m.company_value is None
            else fmt.format_metric(d.id, d.unit, m.company_value),
            value=m.company_value,
            unit=d.unit,
            source=ChatFigureSource.METRIC,
            ticker=ticker,
            metric_id=d.id,
            basis=d.basis,
            note=m.note if m.company_value is None else None,
        )
        p.add(
            f"Peer median, {d.name}",
            null_text(m.note) if m.median is None else fmt.format_metric(d.id, d.unit, m.median),
            value=m.median,
            unit=d.unit,
            source=ChatFigureSource.VALUATION,
            metric_id=d.id,
            basis=d.basis,
            note=m.note if m.median is None else None,
            choice=True,
        )
        if m.percentile is not None:
            p.line(
                f"  {possessive(ticker)} place among those peers: "
                f"{fmt.describe_percentile(m.percentile, 'neutral', 'its peers')} "
                f"(better is {d.better.value})."
            )
    p.line()
    p.line("Each peer's own values:")
    for peer in got.peers:
        cells: list[str] = []
        for m in got.metrics:
            d = registry.get(m.metric_id)
            if d is None:
                continue
            v = peer.values.get(m.metric_id)
            text = "—" if v is None else fmt.format_metric(d.id, d.unit, v)
            left_out = " (left out of the median: outside the usual range)"
            cells.append(
                f"{d.name} {text}" + (left_out if m.metric_id in peer.excluded_from_medians else "")
            )
        p.line(f"- {peer.ticker}: " + "; ".join(cells))
    return p.output(
        f"{count_words(len(got.peers), 'peer')}, {count_words(len(got.metrics), 'metric')}",
        view={
            "ticker": ticker,
            "peers": [x.ticker for x in got.peers],
            "href": f"/research/{ticker}#valuation",
        },
    )


TOOLS: tuple[Tool, ...] = (
    Tool(
        "valuation",
        "A discounted cash flow for one company on Glint's configured default assumptions, "
        "reverse DCF first: the growth today's price implies, then the assumptions, the value "
        "per share that follows from them, and every input with its source. All of it rests on "
        "assumptions and is marked a choice. Use it to describe what expectations a price "
        "holds; never to say what a company is worth. Nothing is stored.",
        ValuationToolInput,
        valuation,
        lambda i: f"Running {possessive(i.ticker.upper())} DCF and reverse DCF",
    ),
    Tool(
        "comps",
        "One company against comparable companies: how the peers were chosen, who they are, "
        "and for each valuation multiple the company's value, the peer median and the "
        "company's place among the peers. This is Glint's outside view: use it before judging "
        "a multiple or a margin on its own.",
        ValuationToolInput,
        comps,
        lambda i: f"Comparing {i.ticker.upper()} with its peers",
    ),
)
