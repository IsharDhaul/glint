"""`glint fixtures`: real trimmed SEC fixtures and the synthetic build (WT-00)."""

import asyncio
import tempfile
from pathlib import Path

import typer

from glint.core.cli_stub import STUB_EXIT_CODE
from glint.core.errors import GlintError
from glint.core.http import SecGateway
from glint.core.log import configure_logging
from glint.fixtures import sec as sec_fixtures

app = typer.Typer(help="Real trimmed SEC fixtures and the synthetic build.", no_args_is_help=True)


@app.command()
def sec(
    out: Path = typer.Option(sec_fixtures.FIXTURE_DIR, help="Where to write the fixtures."),
) -> None:
    """Fetch and trim companyfacts + submissions for the Appendix D tickers (network: SEC)."""
    configure_logging()

    async def run() -> tuple[int, list[str], list[str]]:
        with tempfile.TemporaryDirectory() as work:
            async with SecGateway() as gateway:
                fixtures, tickers_doc, picks = await sec_fixtures.build_fixtures(
                    gateway, Path(work)
                )
        total = sec_fixtures.write_fixtures(fixtures, tickers_doc, picks, out)
        return total, [f.ticker for f in fixtures], picks

    try:
        total, tickers, picks = asyncio.run(run())
    except GlintError as exc:
        typer.echo(f"error: {exc.message}", err=True)
        raise typer.Exit(1) from exc
    typer.echo(f"wrote {len(tickers)} fixtures ({total / 1e6:.1f} MB) to {out}")
    typer.echo("tickers: " + ", ".join(tickers))
    for p in picks:
        typer.echo(f"pick: {p}")


@app.command()
def synthetic() -> None:
    """Build data/builds/synthetic.duckdb and the web mocks."""
    typer.echo("glint fixtures synthetic: not implemented yet (WT-00)")
    raise typer.Exit(STUB_EXIT_CODE)
