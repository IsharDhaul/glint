"""The filing-text tool: what the latest annual report says, from documents already on disk.

The reader is `filingtext.service.cached_filing_text`, which never calls the network. A filing
that is known but not fetched is a null reason, in words, and the answer can offer the filing
page as a card: fetching is the person's click, never a tool's (CHAT.md C3). Every excerpt is
verbatim, with its offsets.
"""

from pydantic import Field

from glint.filingtext.models import Excerpt, FilingText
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

NULL_WORDS = {
    "no_section": "the section that would hold it wasn't found in the filing",
    "not_in_form": "this form has no such section",
    "not_found": "the section exists but nothing in it matched",
    "too_long": "the sentence found was too long to be a one-line description",
}


class FilingTextInput(ToolInput):
    ticker: str = Field(description="The company's ticker, e.g. ADBE")


def _add(p: Printer, ticker: str, e: Excerpt, prefix: str = "") -> None:
    p.line(
        prefix
        + p.excerpt(
            ticker=ticker,
            accession=e.accession,
            document=e.document,
            section=e.section,
            start=e.start,
            end=e.end,
            text=e.text,
        )
    )


def _print(p: Printer, ticker: str, f: FilingText) -> None:
    period = f.report_date.isoformat() if f.report_date else "no period date recorded"
    p.line(
        f"{possessive(ticker)} latest annual report: form {f.form}, accession {f.accession}, "
        f"filed {f.filed.isoformat()}, for the period ending {period}."
    )
    p.line(
        "Everything in quotation marks below is the filing's own words, verbatim. Quote it as "
        "the filing's, and keep your own inference apart from it."
    )
    p.line()
    if f.one_liner is not None:
        p.line("What the company says it does:")
        _add(p, ticker, f.one_liner)
    else:
        why = NULL_WORDS.get(f.one_liner_null_reason or "", "not found")
        p.line(f"What the company says it does: — ({why}).")
    p.line()
    if f.risk_headings:
        p.line("Risk factor headings, in the filing's order (indented: one risk in a group):")
        for h in f.risk_headings:
            _add(p, ticker, h.excerpt, "  " if h.level > 1 else "")
    else:
        why = NULL_WORDS.get(f.risk_headings_null_reason or "", "none found")
        p.line(f"Risk factor headings: — ({why}).")
    p.line()
    searched_null = NULL_WORDS.get(f.searched_null_reason or "", "no section was searched")
    if f.customers is None:
        p.line(f"Customers at a tenth of revenue or more: — ({searched_null}).")
    elif not f.customers:
        p.line("Customers at a tenth of revenue or more: the filing was searched and names none.")
    else:
        p.line("Sentences about customers at a tenth of revenue or more:")
        for c in f.customers:
            _add(p, ticker, c.excerpt)
    if f.expiries is None:
        p.line(f"Dated expiries (patents, leases, contracts, debt): — ({searched_null}).")
    elif not f.expiries:
        p.line("Dated expiries: the filing was searched and none were found.")
    else:
        p.line("Sentences with a dated expiry:")
        for x in f.expiries:
            _add(p, ticker, x.excerpt)
    if f.keywords:
        p.line()
        p.line("How often the filing uses certain words (boilerplate sentences left out):")
        for k in f.keywords:
            p.line(f"- {k.keyword}: {fmt.format_count(k.total)}")
    if f.sections:
        p.line()
        p.line("Sections found: " + "; ".join(f"{s.key} {s.title}" for s in f.sections) + ".")


def filing_text(ctx: ToolContext, i: FilingTextInput) -> ToolOutput:
    found = ctx.company(i.ticker)
    if found is None:
        return unknown_ticker(i.ticker)
    _, ticker = found
    href = f"/research/{ticker}/filing"
    if ctx.build.synthetic:
        return ToolOutput(
            text="No filing text: synthetic companies have no filings.",
            summary="no filings in a synthetic build",
            view={"ticker": ticker, "null_reason": "synthetic_build", "href": None},
        )
    filing, fetched, message = ctx.filing_reader(ticker, ctx.paths)
    if filing is None:
        null_reason = "unavailable" if fetched else "not_fetched"
        text = (
            f"No filing text for {ticker}: its annual report is known but its documents have "
            "not been fetched to this machine. Fetching is the person's action, on the filing "
            "page; offer the open_filing action and do not describe the filing's contents."
            if not fetched
            else f"No filing text for {ticker}: {message}"
        )
        return ToolOutput(
            text=text,
            summary="not fetched yet" if not fetched else "no annual report available",
            view={"ticker": ticker, "null_reason": null_reason, "href": href},
        )
    p = Printer(ctx.ids)
    _print(p, ticker, filing)
    return p.output(
        count_words(len(p.excerpts), "excerpt"),
        view={
            "ticker": ticker,
            "null_reason": None,
            "href": href,
            "accession": filing.accession,
            "form": filing.form,
        },
    )


TOOLS: tuple[Tool, ...] = (
    Tool(
        "filing_text",
        "What a company's latest annual report says, in its own words: its one-line "
        "description of the business, its risk factor headings, sentences about customers at a "
        "tenth of revenue or more, dated expiries (patents, leases, debt), and how often it "
        "uses certain words. Every excerpt is verbatim with its accession and offsets. Use it "
        "for claims about the business itself (what it sells, what it depends on, what it says "
        "could go wrong), which no metric shows. It reads documents already on this machine; "
        "if the filing has not been fetched it says so.",
        FilingTextInput,
        filing_text,
        lambda i: f"Reading {possessive(i.ticker.upper())} annual report",
    ),
)
