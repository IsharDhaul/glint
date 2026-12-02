"""`glint user`: the user database (WT-12 fills these in)."""

import typer

from glint.core.cli_stub import stub_command

app = typer.Typer(help="User database: backup (planned: WT-12)", no_args_is_help=True)
stub_command(app, "backup", "WT-12", "Dated copy of data/user.sqlite in ~/GlintData/backups/")
