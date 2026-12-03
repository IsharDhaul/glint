"""`glint calls`: fictional transcripts and stress reads (WT-28); `eval` lives in WT-30's module."""

import typer

from glint.calls import eval_cli
from glint.core.cli_stub import stub_command

app = typer.Typer(
    help="Fictional earnings calls and stress reads (planned: WT-28; eval: WT-30)",
    no_args_is_help=True,
)
stub_command(app, "synth", "WT-28", "Generate fictional transcripts (deterministic by --seed)")
stub_command(app, "read", "WT-28", "Stress read for one call, e.g. fict-03-2026q3")
app.add_typer(eval_cli.app, name="eval")
