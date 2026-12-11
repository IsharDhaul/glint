"""The build's own facts: what it holds, how fresh it is, and what the universe leaves out.

`build_meta` calls the meta route's reader (`meta_from_connection`) and adds the default
universe's rules from config, so an answer can say who a screen never saw (principle 6).
"""

from glint.api.routers.meta import meta_from_connection
from glint.contracts.enums import ChatFigureSource, Unit
from glint.contracts.screen import Universe
from glint.llm import format as fmt
from glint.nebula.tools.base import (
    Printer,
    Tool,
    ToolContext,
    ToolInput,
    ToolOutput,
    count_words,
)

KIND_WORDS = {
    "operating": "operating companies",
    "spac": "blank-cheque companies",
    "fund": "funds",
    "shell": "shells",
    "no_common_equity": "issuers with no common equity",
    "synthetic": "synthetic companies",
}


class BuildMetaInput(ToolInput):
    pass


def build_meta(ctx: ToolContext, i: BuildMetaInput) -> ToolOutput:
    build = ctx.build
    meta = meta_from_connection(build.pointer, build.cursor(), build.meta)
    p = Printer(ctx.ids)
    p.line(f"Build {build.build_id}.")
    fundamentals = meta.as_of.fundamentals.isoformat() if meta.as_of.fundamentals else None
    p.line(
        f"Filings as of {fmt.format_date(fundamentals)} (the SEC's bulk files); prices as of "
        f"{meta.as_of.prices.isoformat() if meta.as_of.prices else '—'} (the last close held)."
    )

    for warning in meta.warnings:
        p.line(f"Warning from the build: {warning}")

    def count(label: str, n: int, extra: str = "") -> None:
        p.add(
            label,
            fmt.format_count(n),
            value=float(n),
            unit=None,
            source=ChatFigureSource.BUILD,
            extra=extra,
        )

    counts = meta.universe_counts
    if counts is not None:
        p.line()
        p.line("What the build holds:")
        count("Companies in the build", counts.companies)
        for kind, n in sorted(counts.by_kind.items(), key=lambda kv: -kv[1]):
            count(f"Of which {KIND_WORDS.get(kind, kind)}", n)
        for exchange, n in sorted(counts.by_exchange.items(), key=lambda kv: -kv[1]):
            where = "with no exchange recorded" if exchange == "unknown" else f"on {exchange}"
            count(f"Companies {where}", n)
        count("Foreign filers", counts.foreign_filers)
        count(
            "Stale companies",
            counts.stale,
            f"no annual report in the last {meta.universe_rules.stale_annual_report_months} months",
        )
    default = Universe()
    p.line()
    p.line(
        "What a screen leaves out unless it says otherwise (the default universe): companies "
        f"not on {', '.join(e.value for e in default.exchanges)}; "
        f"{', '.join(KIND_WORDS.get(k.value, k.value) for k in default.exclude_kinds)}; stale "
        "companies; companies with tickers but no XBRL financial facts"
        + (
            "."
            if default.avg_dollar_volume_min is None
            else "; and companies whose three-month average daily dollar volume is below the "
            "floor printed next."
        )
    )
    if default.avg_dollar_volume_min is not None:
        p.add(
            "Default dollar-volume floor",
            fmt.format_usd(default.avg_dollar_volume_min),
            value=default.avg_dollar_volume_min,
            unit=Unit.USD,
            source=ChatFigureSource.BUILD,
        )
    p.line(
        "What Glint never holds: news, analyst estimates, live prices, call transcripts of real "
        "companies, and any company that files nothing with the SEC."
    )
    return p.output(
        count_words(len(p.figures), "figure"),
        view={"build_id": build.build_id, "synthetic": meta.synthetic},
    )


TOOLS: tuple[Tool, ...] = (
    Tool(
        "build_meta",
        "What the build holds and how fresh it is: its id, the dates its filings and prices "
        "are as of, how many companies it has by kind and exchange, how many are foreign "
        "filers or stale, and what a screen's default universe leaves out. Use it when a "
        "question turns on coverage or freshness, or before saying what Glint does not cover.",
        BuildMetaInput,
        build_meta,
        lambda i: "Reading what the build holds",
    ),
)
