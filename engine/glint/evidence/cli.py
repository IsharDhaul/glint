"""`glint evidence TICKER --since DATE [--json] [--no-llm]` and `glint evidence eval` (WT-65).

Lists what the SEC published for a company since a date, as evidence items cited by id: filings
(10-K, 10-Q, 8-K with items 2.02, 7.01 or 8.01, and amendments), each 8-K's press release,
risk-factor headings added or removed against the previous 10-K, and guidance sentences quoted
verbatim with a model's label. Each item says the session it is available from.

Network: SEC through `core/http.py`, only for documents not cached yet; the model (about $0.001
a release on Haiku 5.5, $0 when the answer cache has it) unless `--no-llm`.
"""

import asyncio
from datetime import date
from pathlib import Path
from typing import Any

import typer
from rich.console import Console
from typer.core import TyperGroup

from glint.api.build import build_db_path, connect_read_only, read_pointer
from glint.core.errors import GlintError
from glint.core.http import SecGateway
from glint.core.log import configure_logging
from glint.core.paths import Paths
from glint.core.settings import REPO_ROOT, get_settings
from glint.evidence.availability import Calendar
from glint.evidence.models import EvidenceItem, EvidenceKind, EvidenceReport
from glint.evidence.service import build_report, report_json
from glint.fund.prices import PriceBook
from glint.llm.gateway import open_gateway
from glint.user.db import UserDatabase


class _TickerOrCommand(TyperGroup):
    """`glint evidence AAPL …` runs the hidden `show` command; `glint evidence eval` runs eval."""

    def resolve_command(self, ctx: Any, args: list[str]) -> Any:  # typer vendors click
        if args and args[0] not in self.commands and not args[0].startswith("-"):
            return "show", self.commands["show"], args
        return super().resolve_command(ctx, args)


app = typer.Typer(
    cls=_TickerOrCommand,
    help="Filings since a date as evidence: 8-K releases, risk-heading changes, guidance quotes.",
    no_args_is_help=True,
)
console = Console(highlight=False)
EVAL_RUNS = REPO_ROOT / "evals" / "evidence" / "runs"


def _flat(text: str) -> str:
    return " ".join(text.split())


def session_calendar(paths: Paths) -> Calendar:
    """The broker's calendar: the current build's benchmark sessions (`fund/prices.PriceBook`)."""
    pointer = read_pointer(paths)
    if pointer is None:
        raise GlintError("no build yet: the session calendar comes from it; run `glint refresh`")
    con = connect_read_only(build_db_path(pointer, paths))
    book = PriceBook.from_build(con, pointer.build_id)
    if not book.calendar:
        raise GlintError(f"build {pointer.build_id} has no {book.benchmark} sessions")
    source = (
        f"build {pointer.build_id}: {book.benchmark} sessions {book.calendar[0]} to"
        f" {book.latest}, then weekdays (as the broker expects)"
    )
    return Calendar(sessions=book, source=source)


def _line(item: EvidenceItem) -> str:
    if item.kind is EvidenceKind.PRESS_RELEASE:
        head = f"  [cyan]press release[/cyan] {item.document}: “{_flat(item.text or '')}”"
    elif item.kind is EvidenceKind.GUIDANCE:
        label = item.label.value.value if item.label else "—"
        head = (
            f"  [magenta]guidance · {label}[/magenta] [dim](model's label)[/dim]"
            f" “{_flat(item.text or '')}”"
        )
        if item.context is not None:
            head += f"\n      [dim]table: “{_flat(item.context.text)}”[/dim]"
    elif item.kind is EvidenceKind.RISK_HEADING_ADDED:
        head = f"  [green]+ risk heading[/green] “{_flat(item.text or '')}”"
    elif item.kind is EvidenceKind.RISK_HEADING_REMOVED:
        head = (
            f"  [red]− risk heading[/red] “{_flat(item.text or '')}”"
            f" [dim](in {item.source_accession})[/dim]"
        )
    else:
        head = ""
    return f"{head}\n      [dim]{item.id}[/dim]"


def show_report(r: EvidenceReport) -> None:
    console.print(
        f"[bold]{r.ticker}[/bold] {r.company_name} · since {r.since} · filings from the SEC"
        f" bulk download of {r.submissions_as_of}"
    )
    console.print(f"[dim]sessions: {r.calendar}[/dim]")
    if not r.complete:
        console.print(
            f"[yellow]incomplete:[/yellow] the submissions index's recent block starts"
            f" {r.covered_from}; filings before that aren't listed"
        )
    notes: dict[str, list[str]] = {}
    for n in r.notes:
        notes.setdefault(n.accession, []).append(f"{n.code}: {n.message}")
    labels = {lr.accession: lr for lr in r.labels}
    filings = [i for i in r.items if i.kind is EvidenceKind.FILING]
    if not filings:
        console.print("No 10-K, 10-Q or 8-K (items 2.02, 7.01, 8.01) since that date.")
    for f in filings:
        items = f" ({', '.join(f.items)})" if f.items else ""
        console.print(
            f"\n[bold]{f.form}{items}[/bold] {f.accession} · {f.availability}"
            f" → available from [bold]{f.available_from}[/bold]"
        )
        console.print(f"  [dim]{f.url}[/dim]")
        for i in r.items:
            if i.accession == f.accession and i.kind is not EvidenceKind.FILING:
                console.print(_line(i))
        for msg in notes.get(f.accession, []):
            console.print(f"  [dim]· {msg}[/dim]")
        lr = labels.get(f.accession)
        if lr is not None:
            if lr.status == "labelled":
                console.print(
                    f"  [dim]· guidance labels: {lr.labelled} of {lr.units} units by {lr.model}"
                    f" (prompt {lr.prompt_version}), ${lr.cost_usd:.4f}"
                    f"{', cached' if lr.cache_hits else ''}; dropped {len(lr.dropped)}"
                    f"{f', {lr.units_cut} units past the cap' if lr.units_cut else ''}[/dim]"
                )
                for d in lr.dropped:
                    console.print(f"    [yellow]dropped[/yellow] [dim]{d}[/dim]")
            else:
                console.print(f"  [dim]· guidance labels {lr.status}: {lr.reason}[/dim]")
    cost = sum(lr.cost_usd for lr in r.labels)
    console.print(f"\n{len(r.items)} items; model spend ${cost:.4f}")


@app.command("show", hidden=True)
def show(
    ticker: str = typer.Argument(..., help="Ticker, e.g. ADBE."),
    since: str = typer.Option(..., "--since", help="ISO date: filings accepted on or after it."),
    as_json: bool = typer.Option(False, "--json", help="Print the report as JSON."),
    no_llm: bool = typer.Option(False, "--no-llm", help="Don't label guidance (no model call)."),
) -> None:
    """Evidence items for TICKER since a date."""
    configure_logging()
    try:
        since_day = date.fromisoformat(since)
    except ValueError:
        typer.echo(f"error: --since {since!r} is not an ISO date (YYYY-MM-DD)", err=True)
        raise typer.Exit(2) from None
    settings = get_settings()
    paths = Paths.from_settings(settings)
    try:
        calendar = session_calendar(paths)
        labeller = None
        if not no_llm:
            labeller = open_gateway(settings, user_db=UserDatabase(paths.user_db))
        report = asyncio.run(
            build_report(
                ticker, since_day, paths=paths, calendar=calendar, sec=SecGateway, labeller=labeller
            )
        )
    except GlintError as exc:
        typer.echo(f"error: {exc.message}", err=True)
        raise typer.Exit(1) from exc
    if as_json:
        typer.echo(report_json(report).decode())
        return
    show_report(report)


@app.command("eval")
def eval_command(
    limit: int | None = typer.Option(None, min=1, help="Only the first N press releases."),
    yes: bool = typer.Option(False, "--yes", help="Don't ask before spending."),
    out: Path = typer.Option(EVAL_RUNS, help="Where the run record goes."),
) -> None:
    """Label the hand-labelled press releases in evals/evidence/ and score them. Costs money."""
    from glint.evidence.eval_cli import run_eval_command  # noqa: PLC0415 (only eval needs it)

    run_eval_command(limit, yes=yes, out=out)
