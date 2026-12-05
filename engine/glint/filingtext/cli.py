"""`glint text TICKER [--10q] [--accession A] [--json] [--all]` (WT-24 step 4).

Prints the latest annual report's sections, business one-liner, risk-factor headings, customers
at 10% or more, dated expiries and keyword counts. Each excerpt shows its document, section and
character offsets; `--json` prints the whole extraction. Network: SEC, through `core/http.py`,
only for documents not cached yet.
"""

import asyncio

import typer
from rich.console import Console
from rich.table import Table

from glint.core.errors import GlintError
from glint.core.http import SecGateway
from glint.core.log import configure_logging
from glint.core.paths import Paths
from glint.filingtext.models import Excerpt, FilingText
from glint.filingtext.service import Company, read_filing_text

app = typer.Typer(
    help="Filing text: sections and verbatim excerpts with offsets (10-K/10-Q/20-F/40-F).",
    invoke_without_command=True,
    context_settings={"allow_interspersed_args": True},
)
console = Console(highlight=False)
_SHOW = 8  # rows per list unless --all


def _loc(x: Excerpt) -> str:
    return f"[dim]{x.document} · {x.section or '—'} · {x.start}–{x.end}[/dim]"


def _flat(text: str) -> str:
    """For the terminal only: line breaks inside an excerpt shown as spaces."""
    return " ".join(text.split())


def _null(reason: str | None) -> str:
    return f"[yellow]—[/yellow] [dim]({reason})[/dim]"


def show(company: Company, ft: FilingText, show_all: bool) -> None:
    limit = None if show_all else _SHOW
    console.print(
        f"[bold]{company.ticker}[/bold] {company.name} · {ft.form} filed {ft.filed}"
        f" (period {ft.report_date or '—'}) · {ft.accession} · extractor {ft.extractor_version}"
    )
    console.print(f"[dim]{ft.url}[/dim]")
    for d in ft.documents:
        mark = "read" if d.read else "skipped"
        console.print(f"  {d.type:<9} {d.name}  {d.chars:>9,} chars  {mark}: {d.reason}")

    table = Table(title=f"Sections ({len(ft.sections)})", title_justify="left")
    for col in ("key", "title", "start", "chars"):
        table.add_column(col, justify="right" if col in ("start", "chars") else "left")
    for s in ft.sections[:limit] if limit and len(ft.sections) > 3 * limit else ft.sections:
        table.add_row(s.key, _flat(s.title)[:70], f"{s.start:,}", f"{s.end - s.start:,}")
    console.print(table)
    if limit and len(ft.sections) > 3 * limit:
        console.print(f"[dim]  … {len(ft.sections) - limit} more (--all)[/dim]")

    console.print("\n[bold]Business one-liner[/bold]")
    if ft.one_liner is None:
        console.print("  " + _null(ft.one_liner_null_reason))
    else:
        console.print(f"  “{_flat(ft.one_liner.text)}”  {_loc(ft.one_liner)}")

    console.print(f"\n[bold]Risk-factor headings[/bold] ({len(ft.risk_headings)})")
    if not ft.risk_headings:
        console.print("  " + _null(ft.risk_headings_null_reason))
    for r in ft.risk_headings[:limit]:
        indent = "  " if r.level == 1 else "    "
        console.print(f"{indent}{_flat(r.excerpt.text)}  {_loc(r.excerpt)}")
    if limit and len(ft.risk_headings) > limit:
        console.print(f"[dim]    … {len(ft.risk_headings) - limit} more (--all)[/dim]")

    console.print(f"\n[bold]Customers at 10% or more[/bold] ({len(ft.customers)})")
    for c in ft.customers[:limit]:
        console.print(f"  [{', '.join(c.percents)}] “{_flat(c.excerpt.text)}”  {_loc(c.excerpt)}")

    console.print(f"\n[bold]Dated expiries[/bold] ({len(ft.expiries)})")
    for e in ft.expiries[:limit]:
        console.print(f"  {e.date.text}: “{_flat(e.excerpt.text)}”  {_loc(e.excerpt)}")
    if limit and len(ft.expiries) > limit:
        console.print(f"[dim]  … {len(ft.expiries) - limit} more (--all)[/dim]")

    console.print("\n[bold]Keywords[/bold] (hits in sections; boilerplate sentences left out)")
    hits = [k for k in ft.keywords if k.total or k.boilerplate_skipped]
    for k in hits:
        top = sorted(k.by_section.items(), key=lambda kv: -kv[1])[:3]
        where = ", ".join(f"{s} {n}" for s, n in top)
        skipped = (
            f"  [dim](+{k.boilerplate_skipped} boilerplate)[/dim]" if k.boilerplate_skipped else ""
        )
        console.print(f"  {k.keyword:<24} {k.total:>4}  [dim]{where}[/dim]{skipped}")
    none = [k.keyword for k in ft.keywords if not k.total and not k.boilerplate_skipped]
    if none:
        console.print(f"  [dim]no hits: {', '.join(none)}[/dim]")


@app.callback()
def text(
    ticker: str = typer.Argument(..., help="Ticker, e.g. AAPL."),
    ten_q: bool = typer.Option(
        False, "--10q", help="The latest 10-Q instead of the annual report."
    ),
    accession: str | None = typer.Option(
        None, help="A specific filing, e.g. 0000320193-26-000026."
    ),
    as_json: bool = typer.Option(False, "--json", help="Print the whole extraction as JSON."),
    show_all: bool = typer.Option(False, "--all", help="Every row, not the first few."),
) -> None:
    """Sections and verbatim excerpts, with offsets, from a company's latest filing."""
    configure_logging()
    paths = Paths.from_settings()

    async def run() -> tuple[Company, FilingText]:
        async with SecGateway() as gateway:
            company, ft, _ = await read_filing_text(
                ticker, paths=paths, gateway=gateway, quarterly=ten_q, accession=accession
            )
        return company, ft

    try:
        company, ft = asyncio.run(run())
    except GlintError as exc:
        typer.echo(f"error: {exc.message}", err=True)
        raise typer.Exit(1) from exc
    if as_json:
        typer.echo(ft.model_dump_json(indent=2))
        return
    show(company, ft, show_all)
