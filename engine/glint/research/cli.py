"""`glint research TICKER [--no-llm] [--json]` (WT-29): a sourced research report.

Makes a report on the current build, stores it as a new immutable version in the user database,
and prints it: the narrative where there is one, every figure with its period and filing, the
filing excerpts, and the cost. Without a key (or with --no-llm) it prints the plain report and
says why there's no narrative.
"""

import typer
from rich.console import Console
from rich.table import Table

from glint.core.errors import GlintError
from glint.core.log import configure_logging
from glint.research.digest import Digest, Figure
from glint.research.narrative import Narrative
from glint.research.service import generate_report

app = typer.Typer(
    help="Research report where every number is a sourced claim",
    context_settings={"allow_interspersed_args": True},
)
console = Console(highlight=False)


def _src(f: Figure) -> str:
    bits = [
        f.basis.value.upper() if f.basis else "",
        f.period_end.isoformat() if f.period_end else "",
    ]
    if f.accession:
        bits.append(f.accession)
    if f.choice:
        bits.append("chosen assumption")
    return " · ".join(b for b in bits if b)


def _figures(title: str, figs: list[Figure]) -> None:
    t = Table(title=title, title_justify="left", show_header=False, box=None, pad_edge=False)
    t.add_column("label")
    t.add_column("value", justify="right")
    t.add_column("source", style="dim")
    for f in figs:
        note = f" ({f.note.code.value})" if f.note else ""
        t.add_row(f.label, f.display, _src(f) + note)
    console.print(t)


def show(digest: Digest, narrative: Narrative, report_id: str, mode: str, why: str | None) -> None:
    c = digest.company
    console.print(
        f"[bold]{c.display_name or c.name}[/bold] ({c.ticker}) · {c.sector} · "
        f"{c.sic_description or '—'}"
    )
    console.print(
        f"[dim]report {report_id} · build {digest.build_id} · digest v{digest.version} · {mode}"
        f"{' · prompt ' + narrative.prompt_version if narrative.prompt_version else ''}[/dim]"
    )
    if why:
        console.print(f"[yellow]No narrative:[/yellow] {why}")
    for s in narrative.sections:
        console.print(f"\n[bold]{s.title}[/bold]")
        if s.text is not None:
            console.print(s.text)
        else:
            console.print(f"[dim]— {s.message or 'no narrative'}[/dim]")
    console.print()
    for g in digest.key_figures:
        _figures(g.key.replace("_", " ").title(), g.figures)
    for h in digest.history:
        _figures(f"History: {h.label}", h.points)
    for fl in digest.flags:
        console.print(f"[bold]Flag[/bold] {fl.flag_id} ({fl.severity}): {fl.question}")
        if fl.evidence:
            _figures("evidence", fl.evidence)
    v = digest.valuation
    if v.comps is not None:
        console.print(f"[bold]Comps[/bold]: {v.comps.peer_rule}")
        console.print("[dim]peers: " + ", ".join(p.ticker for p in v.comps.peers) + "[/dim]")
        for g in v.comps.metrics:
            _figures(g.key, g.figures)
    else:
        console.print(f"Comps: — {v.comps_null_reason}")
    if v.dcf is not None:
        _figures("DCF (base case on configured defaults)", [*v.dcf.assumptions, *v.dcf.result])
        _figures("DCF inputs", v.dcf.inputs)
    else:
        console.print(f"DCF: — {v.dcf_null_reason}")
    f = digest.filing
    if f is not None:
        console.print(
            f"\n[bold]{f.form}[/bold] {f.accession} filed {f.filed.isoformat()} · {f.url}"
        )
        if f.one_liner:
            console.print(f"“{f.one_liner.text}”")
        for q in f.risk_headings:
            console.print(f"  • {q.text}")
    else:
        console.print(f"Filing text: — {digest.filing_null_reason}")
    cat = digest.catalysts
    nxt = cat.next_filing_text or f"— {cat.next_filing_null_reason}"
    console.print(f"\n[bold]Next filing[/bold]: {nxt}")
    console.print(f"\n[dim]model cost ${narrative.cost_usd:.4f}[/dim]")
    console.print("[dim]Educational tool. Not investment advice.[/dim]")


@app.callback(invoke_without_command=True)
def research(
    ticker: str = typer.Argument(..., help="Ticker, e.g. ADBE."),
    no_llm: bool = typer.Option(False, "--no-llm", help="The plain report: no model calls."),
    as_json: bool = typer.Option(False, "--json", help="Print the stored report as JSON."),
) -> None:
    """Make and store a research report where every number is a sourced claim."""
    configure_logging()
    try:
        made = generate_report(ticker, no_llm=no_llm)
    except GlintError as exc:
        typer.echo(f"error: {exc.message}", err=True)
        raise typer.Exit(1) from exc
    r = made.report
    if as_json:
        typer.echo(r.model_dump_json(indent=2))
        return
    show(made.digest, made.narrative, r.id, r.mode.value, r.plain_reason)
