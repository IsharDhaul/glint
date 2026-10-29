"""`glint ingest sec` (WT-01): download the SEC bulk files (bulk only; never per-company calls)."""

import asyncio

import typer
from rich.console import Console
from rich.table import Table

from glint.core.errors import GlintError
from glint.core.http import SecGateway
from glint.core.log import configure_logging
from glint.core.paths import Paths
from glint.ingest.sec.download import DownloadReport, run_download

app = typer.Typer(help="Download (and later extract) the SEC bulk files.")
console = Console()


def _print_report(report: DownloadReport) -> None:
    table = Table(title=f"SEC bulk files → {report.folder}")
    table.add_column("file")
    table.add_column("status")
    table.add_column("MB", justify="right")
    for f in report.files:
        table.add_row(f.name, "downloaded" if f.changed else "unchanged", f"{f.bytes / 1e6:,.1f}")
    console.print(table)
    if report.unchanged:
        console.print("Nothing changed since the last download (no-op).")
    for p in report.removed_folders:
        console.print(f"pruned old folder {p.name}")


@app.callback(invoke_without_command=True)
def ingest_sec() -> None:
    """Fetch companyfacts.zip, submissions.zip and company_tickers_exchange.json."""
    configure_logging()
    paths = Paths.from_settings()

    async def run() -> DownloadReport:
        async with SecGateway() as gateway:
            return await run_download(gateway, paths.raw_dir)

    try:
        report = asyncio.run(run())
    except GlintError as exc:
        console.print(f"[red]error:[/red] {exc.message}")
        raise typer.Exit(1) from exc
    _print_report(report)
