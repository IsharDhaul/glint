"""The stored-work tools: the person's latest research report and pitch on a company.

Both read `user.sqlite` on a connection that can't write. Neither generates anything: a report or
a pitch that doesn't exist is said to be missing, and making one is a card the person clicks
(CHAT.md C3). A stored report's figures come from its digest, with the display strings it was
written from; its prose is an earlier model's, already checked against those figures.
"""

from pydantic import Field

from glint.contracts.enums import ChatFigureSource, ClaimSource
from glint.llm import format as fmt
from glint.nebula.tools.base import (
    Printer,
    Tool,
    ToolContext,
    ToolInput,
    ToolOutput,
    count_words,
    possessive,
    unknown_ticker,
)
from glint.pitch.service import get_pitch, list_pitches
from glint.research.digest import Figure
from glint.research.store import get_digest, latest_report

_SOURCES = {
    ClaimSource.METRIC: ChatFigureSource.METRIC,
    ClaimSource.LINE_ITEM: ChatFigureSource.LINE_ITEM,
    ClaimSource.PRICE: ChatFigureSource.PRICE,
    ClaimSource.VALUATION: ChatFigureSource.VALUATION,
    ClaimSource.FILING_TEXT: ChatFigureSource.LINE_ITEM,
}


class StoredInput(ToolInput):
    ticker: str = Field(description="The company's ticker, e.g. ADBE")


def _figure(p: Printer, ticker: str, f: Figure) -> None:
    source = _SOURCES[f.source_kind]
    p.add(
        f.label,
        f.display,
        value=f.value,
        unit=f.unit,
        source=source,
        ticker=ticker,
        metric_id=f.source_id if source is ChatFigureSource.METRIC else None,
        line_item=f.source_id if f.source_kind is ClaimSource.LINE_ITEM else None,
        basis=f.basis,
        period_end=f.period_end,
        accession=f.accession,
        note=f.note,
        choice=f.choice,
    )


def stored_research(ctx: ToolContext, i: StoredInput) -> ToolOutput:
    found = ctx.company(i.ticker)
    if found is None:
        return unknown_ticker(i.ticker)
    entry, ticker = found
    href = f"/research/{ticker}"
    with ctx.user() as con:
        report = latest_report(con, ctx.owner_id, entry.cik)
        digest = get_digest(con, ctx.owner_id, report.id) if report is not None else None
    if report is None:
        return ToolOutput(
            text=f"No research report on {ticker} is stored. Generating one is the person's "
            "action on the research page (it calls a model and costs money): offer the "
            "generate_report action. The other tools still read the build directly.",
            summary="none stored",
            view={"ticker": ticker, "report_id": None, "href": href},
        )
    p = Printer(ctx.ids)
    made = report.created_at.date().isoformat()
    kind = "with a narrative" if report.mode.value == "full" else "figures only"
    p.line(
        f"The latest stored research report on {ticker}: written {made} on build "
        f"{report.build_id}, {kind}."
    )
    if report.build_id != ctx.build.build_id:
        p.line(
            f"It was written on an earlier build than the current one ({ctx.build.build_id}): "
            "its figures are as of that build, and the build's tools may print newer ones. "
            "Say which you are using."
        )
    if report.plain_reason:
        p.line(f"It has no narrative: {report.plain_reason}")
    for section in report.sections:
        if section.text:
            p.line()
            p.line(f"{section.title} (the report's prose, written by a model and checked):")
            p.line(section.text)
    if digest is not None:
        for group in digest.key_figures:
            p.line()
            p.line(f"The report's figures, {group.key.replace('_', ' ')}:")
            for f in group.figures:
                _figure(p, ticker, f)
        if digest.flags:
            p.line()
            p.line("Questions the build raised when the report was written:")
            for flag in digest.flags:
                p.line(f"- {flag.question}")
    return p.output(
        f"written {made}; {count_words(len(p.figures), 'figure')}",
        view={"ticker": ticker, "report_id": report.id, "href": href},
    )


def stored_pitch(ctx: ToolContext, i: StoredInput) -> ToolOutput:
    found = ctx.company(i.ticker)
    if found is None:
        return unknown_ticker(i.ticker)
    entry, ticker = found
    tickers = {t.upper() for t in entry.tickers}
    with ctx.user() as con:
        mine = [s for s in list_pitches(con, ctx.owner_id) if s.ticker.upper() in tickers]
        pitch = get_pitch(con, ctx.owner_id, mine[0].id) if mine else None
    if pitch is None:
        return ToolOutput(
            text=f"No pitch on {ticker} is stored. A pitch is made from a stored research "
            "report on the pitches page, which is the person's action.",
            summary="none stored",
            view={"ticker": ticker, "pitch_id": None, "href": "/pitches"},
        )
    p = Printer(ctx.ids)
    made = pitch.created_at.date().isoformat()
    p.line(
        f"The latest stored pitch on {ticker}: a {pitch.direction.value} pitch written {made} "
        "from a stored research report. A pitch argues one side on purpose: report it as the "
        "pitch's argument, not as Glint's view or yours."
    )
    for section in pitch.sections:
        p.line()
        if section.text:
            p.line(f"{section.title}:")
            p.line(section.text)
        elif section.note is not None:
            p.line(f"{section.title}: no words ({section.note.message})")
    if pitch.sizing is not None:
        p.line()
        p.add(
            "Largest position size that passes every mandate limit",
            fmt.format_frac(pitch.sizing.max_size),
            value=pitch.sizing.max_size,
            unit="frac",
            source=ChatFigureSource.FUND,
            ticker=ticker,
            extra=f"of the fund's value, under mandate version {pitch.sizing.mandate_version}"
            + ("" if pitch.sizing.fund_can_act else "; the paper fund cannot act on a short"),
        )
    return p.output(
        f"a {pitch.direction.value} pitch written {made}",
        view={"ticker": ticker, "pitch_id": pitch.id, "href": f"/pitches/{pitch.id}"},
    )


TOOLS: tuple[Tool, ...] = (
    Tool(
        "stored_research",
        "The person's latest stored research report on a company: when and on which build it "
        "was written, its prose by section, its key figures with their sources, and the "
        "questions the build raised. Use it when the person refers to their report, or to see "
        "what has already been written before repeating it. It never generates a report.",
        StoredInput,
        stored_research,
        lambda i: f"Reading {possessive(i.ticker.upper())} stored research report",
    ),
    Tool(
        "stored_pitch",
        "The person's latest stored pitch on a company: its direction, its sections and the "
        "position size the mandate would allow. Use it when the person asks about their pitch. "
        "It never makes a pitch.",
        StoredInput,
        stored_pitch,
        lambda i: f"Reading {possessive(i.ticker.upper())} stored pitch",
    ),
)
