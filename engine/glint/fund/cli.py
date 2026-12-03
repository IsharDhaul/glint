"""`glint fund`: the paper fund (WT-26); `run` lives in WT-33's module (agents/cli.py)."""

import typer

from glint.agents import cli as agents_cli
from glint.core.cli_stub import stub_command

app = typer.Typer(help="Paper fund (planned: WT-26; run: WT-33)", no_args_is_help=True)
stub_command(app, "init", "WT-26", "Start the paper fund (--capital, default from config)")
stub_command(app, "nav", "WT-26", "NAV per session against SPY (price return only)")
stub_command(app, "ledger", "WT-26", "Ledger events, hash-chained (--tail N)")
stub_command(app, "replay", "WT-26", "Replay the fund over past sessions with the replay clock")
app.add_typer(agents_cli.run_app, name="run")
