"""`glint smoke [--expectations FILE]` (WT-09 step 4): presets, Appendix D company lookups and
search cases on the current build, through the API in-process (no server, no network). Exits 1
on any failure."""

# Starlette's TestClient is untyped without the optional httpx2 package.
# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false
from pathlib import Path

import typer
from fastapi.testclient import TestClient
from rich.console import Console
from rich.table import Table

from glint.api.app import create_app
from glint.contracts.metrics import load_registry
from glint.smoke.checks import EXPECTATIONS_FILE, load_expectations, run_smoke

app = typer.Typer(help="Presets and company lookups on a real build.")
console = Console()


@app.callback(invoke_without_command=True)
def smoke(
    *,
    expectations: Path = typer.Option(
        EXPECTATIONS_FILE, "--expectations", help="Expected kinds, null reasons, search hits."
    ),
) -> None:
    """Every preset, every Appendix D company and the search cases; non-zero exit on a failure."""
    with TestClient(create_app()) as client:
        checks = run_smoke(client, load_expectations(expectations), load_registry())

    table = Table(title="glint smoke")
    for col in ("", "group", "check", "detail"):
        table.add_column(col)
    for c in checks:
        mark = "[green]ok[/green]" if c.ok else "[red]FAIL[/red]"
        table.add_row(mark, c.group, c.name, c.detail if c.ok else "; ".join(c.problems))
    console.print(table)

    failed = [c for c in checks if not c.ok]
    console.print(f"{len(checks) - len(failed)}/{len(checks)} checks passed")
    if failed:
        raise typer.Exit(1)
