"""`glint llm`: model spend and recordings (WT-21)."""

from dataclasses import replace
from typing import Annotated

import typer

from glint.contracts.enums import LlmMode
from glint.core.cli_stub import stub_command
from glint.core.settings import get_settings
from glint.llm.config import GatewayConfig
from glint.llm.gateway import open_gateway, recordings_dir
from glint.llm.suites import resolve_suite
from glint.llm.transport import LlmError
from glint.user.db import new_id

app = typer.Typer(help="Model gateway: usage, recordings", no_args_is_help=True)
stub_command(app, "usage", "WT-21", "Month-to-date model spend against the budget")


@app.command()
def record(
    suite: Annotated[str, typer.Argument(help="A suite name (e.g. gateway) or module:function")],
    yes: Annotated[bool, typer.Option("--yes", help="Don't ask before spending")] = False,
) -> None:
    """Record model answers for a test suite. Calls the API: costs money (capped per run)."""
    settings = get_settings()
    cfg = replace(GatewayConfig.resolve(settings), mode=LlmMode.RECORD)
    try:
        folder_name, run = resolve_suite(suite)
        folder = recordings_dir(folder_name)
    except LlmError as exc:
        typer.echo(f"glint llm record: {exc.message}", err=True)
        raise typer.Exit(2) from exc
    if cfg.api_key is None:
        typer.echo(
            "glint llm record: needs ANTHROPIC_API_KEY (record mode calls the API)", err=True
        )
        raise typer.Exit(2)
    if not yes:
        typer.confirm(
            f"Record suite {suite!r} into {folder}? This calls the API and costs money "
            f"(at most ${cfg.run_budget_usd:.2f} for this run).",
            abort=True,
        )
    gateway = open_gateway(settings, suite=folder_name, cfg=cfg)
    run_id = f"record-{folder_name}-{new_id()[:8]}"
    results = run(gateway, run_id)
    total = 0.0
    for r in results:
        total += r.cost_usd
        status = "grounded" if r.ok else f"plain view ({r.plain_reason})"
        typer.echo(
            f"  {r.prompt_name} v{r.prompt_version} on {r.model}: {status}, ${r.cost_usd:.4f}"
        )
    written = sorted(folder.glob("*.json")) if folder.exists() else []
    typer.echo(f"{len(results)} calls, ${total:.4f}; {len(written)} recordings in {folder}")
