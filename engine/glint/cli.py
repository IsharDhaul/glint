"""The `glint` CLI. Every sub-app is pre-registered here (WT-00; waves 5–10 by WT-18); worktrees
fill in their own module and never edit this file."""

import typer

from glint.api import cli as api_cli
from glint.calls import cli as calls_cli
from glint.core.settings import ForeignCheckoutError, check_checkout
from glint.evidence import cli as evidence_cli
from glint.filingtext import cli as text_cli
from glint.financials import cli as financials_cli
from glint.fixtures import cli as fixtures_cli
from glint.fund import cli as fund_cli
from glint.ingest import cli as ingest_cli
from glint.ingest.prices import price_cli
from glint.llm import cli as llm_cli
from glint.metrics import cli as metrics_cli
from glint.nebula import cli as nebula_cli
from glint.pipeline import cli as pipeline_cli
from glint.pitch import cli as pitch_cli
from glint.quality import cli as quality_cli
from glint.research import cli as research_cli
from glint.screen import cli as screen_cli
from glint.smoke import cli as smoke_cli
from glint.universe import cli as universe_cli
from glint.user import cli as user_cli
from glint.valuation import cli as valuation_cli

app = typer.Typer(
    name="glint",
    help="Glint: fundamentals-first US stock screener.",
    no_args_is_help=True,
    pretty_exceptions_show_locals=False,
)


@app.callback()
def _main() -> None:
    try:
        check_checkout()
    except ForeignCheckoutError as exc:
        typer.echo(f"error: {exc}", err=True)
        raise typer.Exit(2) from None


app.add_typer(fixtures_cli.app, name="fixtures")
app.add_typer(ingest_cli.app, name="ingest")
app.add_typer(universe_cli.app, name="universe")
app.add_typer(price_cli.app, name="price")
app.add_typer(financials_cli.app, name="financials")
app.add_typer(metrics_cli.app, name="metrics")
app.add_typer(screen_cli.app, name="screen")
app.add_typer(pipeline_cli.app, name="refresh")
app.add_typer(api_cli.app, name="serve")
app.add_typer(quality_cli.app, name="audit")
app.add_typer(smoke_cli.app, name="smoke")

# Waves 5–10 (PLAN.md; stubs from WT-18). Each says which worktree builds it.
app.add_typer(user_cli.app, name="user")
app.add_typer(llm_cli.app, name="llm")
app.add_typer(text_cli.app, name="text")
app.add_typer(valuation_cli.app, name="valuation")
app.add_typer(research_cli.app, name="research")
app.add_typer(calls_cli.app, name="calls")
app.add_typer(pitch_cli.app, name="pitch")
app.add_typer(fund_cli.app, name="fund")

# Wave 14 (Nebula, docs/nebula/NEBULA.md).
app.add_typer(evidence_cli.app, name="evidence")

# Wave 15 (Nebula's chat, docs/nebula/CHAT.md): a stub from its contract PR; WT-71 builds it.
app.add_typer(nebula_cli.app, name="nebula")
