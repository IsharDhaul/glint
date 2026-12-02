"""`glint llm`: model spend and recordings (WT-21 fills these in)."""

import typer

from glint.core.cli_stub import stub_command

app = typer.Typer(help="Model gateway: usage, recordings (planned: WT-21)", no_args_is_help=True)
stub_command(app, "usage", "WT-21", "Month-to-date model spend against the budget")
stub_command(app, "record", "WT-21", "Record model answers for a test suite (costs money)")
