"""`glint fixtures`: real trimmed SEC fixtures and the synthetic build (WT-00)."""

import typer

from glint.core.cli_stub import STUB_EXIT_CODE

app = typer.Typer(help="Real trimmed SEC fixtures and the synthetic build.", no_args_is_help=True)


@app.command()
def sec() -> None:
    """Fetch and trim companyfacts + submissions for the Appendix D tickers."""
    typer.echo("glint fixtures sec: not implemented yet (WT-00)")
    raise typer.Exit(STUB_EXIT_CODE)


@app.command()
def synthetic() -> None:
    """Build data/builds/synthetic.duckdb and the web mocks."""
    typer.echo("glint fixtures synthetic: not implemented yet (WT-00)")
    raise typer.Exit(STUB_EXIT_CODE)
