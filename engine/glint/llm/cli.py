"""`glint llm`: model spend and recordings (WT-21)."""

from contextlib import closing
from dataclasses import replace
from datetime import UTC, datetime
from typing import Annotated, Any

import typer

from glint.contracts.enums import LlmMode
from glint.core.paths import Paths
from glint.core.settings import get_settings
from glint.llm import format as fmt
from glint.llm.chat import Round
from glint.llm.client import Completion
from glint.llm.config import GatewayConfig
from glint.llm.gateway import open_gateway, recordings_dir
from glint.llm.ladder import Thresholds, holds_this_month, ladder_step
from glint.llm.suites import resolve_suite
from glint.llm.transport import FillMissingTransport, LlmError
from glint.llm.usage import (
    GroupBy,
    PromptCache,
    UsageGroup,
    prompt_cache,
    usage_groups,
    usage_summary,
)
from glint.user.db import UserDatabase, new_id

app = typer.Typer(help="Model gateway: usage, recordings", no_args_is_help=True)


@app.command()
def usage(
    by: Annotated[
        list[GroupBy] | None,
        typer.Option(
            "--by",
            help="Group the month's calls: purpose, model, or both (--by purpose --by model)",
        ),
    ] = None,
) -> None:
    """Month-to-date model spend against the budget (UTC calendar month)."""
    settings = get_settings()
    cfg = GatewayConfig.resolve(settings)
    db = UserDatabase(Paths.from_settings(settings).user_db)
    owner = db.ensure()
    now = datetime.now(UTC)
    keys = list(dict.fromkeys(by or []))
    with closing(db.connect()) as con:
        u = usage_summary(con, owner.id, now, cfg)
        pc = prompt_cache(con, owner.id, now)
        holds = holds_this_month(con, owner.id, now)
        groups = (
            usage_groups(
                con,
                owner.id,
                now,
                by=keys,
                prices=cfg.prices,
                batch_fraction=cfg.batch_price_fraction,
            )
            if keys
            else []
        )
    share = u.spent_usd / u.monthly_budget_usd
    flag = "  ⚠ over the warning line" if share >= u.warn_fraction else ""
    typer.echo(f"Model spend, {u.month:%B %Y} to date (UTC)")
    typer.echo(
        f"  ${u.spent_usd:,.4f} of {fmt.format_price(u.monthly_budget_usd)}"
        f" ({fmt.format_frac(share)}); warn at {fmt.format_frac(u.warn_fraction)},"
        f" per-run cap {fmt.format_price(u.run_budget_usd)}{flag}"
    )
    typer.echo(
        f"  {fmt.format_count(u.calls)} calls, {fmt.format_count(u.cache_hits)} answered from"
        " Glint's answer cache"
    )
    typer.echo(f"  {prompt_cache_line(pc)} (breakpoint TTL {cfg.context_ttl})")
    for line in ladder_lines(u.spent_usd, cfg.ladder, holds):
        typer.echo(f"  {line}")
    if keys:
        for line in group_lines(keys, groups):
            typer.echo(line)
    else:
        for p in u.by_purpose:
            typer.echo(
                f"    {p.purpose:<28} {fmt.format_count(p.calls):>6} calls  ${p.cost_usd:>10,.4f}"
            )
    if u.model_available:
        models = " / ".join(cfg.models[r] for r in sorted(cfg.models))
        typer.echo(f"Model: on ({cfg.mode.value}; {models})")
    else:
        typer.echo("Model: off (no ANTHROPIC_API_KEY): model sections show the plain view")


def usd_text(v: float | None) -> str:
    """Dollars to 4 places; a negative saving (a cache write not yet read) as "−$0.0004"."""
    if v is None:
        return "—"
    v = round(v, 4) + 0.0  # + 0.0 turns -0.0 into 0.0
    return f"−${-v:,.4f}" if v < 0 else f"${v:,.4f}"


def group_lines(keys: list[GroupBy], groups: list[UsageGroup]) -> list[str]:
    """The month by the keys asked for: calls, spend, cache hit rate, and what caching and batching
    saved at today's prices ("—": a model without a price, so no saving is claimed)."""
    widths = {GroupBy.PURPOSE: 20, GroupBy.MODEL: 18}
    head = " ".join(f"{k.value:<{widths[k]}}" for k in keys)
    lines = [
        f"  {head} {'calls':>6} {'batch':>6} {'spend':>10} {'cache hit':>9}"
        f" {'cache saved':>11} {'batch saved':>11}"
    ]
    for g in groups:
        name = " ".join(f"{v:<{widths[k]}}" for k, v in zip(keys, g.key, strict=True))
        rate = "—" if g.hit_rate is None else fmt.format_frac(g.hit_rate)
        lines.append(
            f"  {name} {fmt.format_count(g.calls):>6} {fmt.format_count(g.batch_calls):>6}"
            f" {usd_text(g.cost_usd):>10} {rate:>9} {usd_text(g.cache_saving_usd):>11}"
            f" {usd_text(g.batch_saving_usd):>11}"
        )
    cache = [g.cache_saving_usd for g in groups]
    batch = [g.batch_saving_usd for g in groups]
    total_cache = None if None in cache else sum(c for c in cache if c is not None)
    total_batch = None if None in batch else sum(b for b in batch if b is not None)
    lines.append(
        f"  saved this month at today's prices: prompt cache {usd_text(total_cache)},"
        f" batch {usd_text(total_batch)}; answer-cache hits aren't priced (they store no tokens)"
    )
    return lines


def ladder_lines(
    spent: float, thresholds: Thresholds, holds: list[tuple[str, str | None, int]]
) -> list[str]:
    """The spend ladder: where this month stands, and what each step held back."""
    rungs = [
        f"{name} at {fmt.format_price(v)}"
        for name, v in (("reduce", thresholds.reduce_usd), ("essential", thresholds.essential_usd))
        if v is not None
    ]
    if not rungs:
        return ["spend ladder: no steps set"]
    step = ladder_step(spent, thresholds)
    now = "below every step" if step is None else f"at the {step.value} step"
    lines = [f"spend ladder: {now} ({', '.join(rungs)})"]
    for name, purpose, n in holds:
        lines.append(f"  {name}: held back {fmt.format_count(n)} × {purpose or 'unnamed work'}")
    return lines


def prompt_cache_line(pc: PromptCache) -> str:
    if pc.hit_rate is None:
        return "prompt cache: no prompt tokens this month"
    return (
        f"prompt cache: {fmt.format_frac(pc.hit_rate)} of {fmt.format_count(pc.prompt_tokens)}"
        f" prompt tokens read from it; {fmt.format_count(pc.write_tokens)} written"
        f" ({fmt.format_count(pc.write_1h_tokens)} for one hour)"
    )


def result_status(r: Completion[Any] | Round) -> str:
    """One recorded call in a few words: an answer's check, or what a chat round did."""
    if not r.ok:
        return f"plain view ({r.plain_reason})"
    if not isinstance(r, Round):
        return "grounded"
    did = (
        "called " + ", ".join(str(u["name"]) for u in r.tool_uses) if r.wants_tools else "answered"
    )
    read = fmt.format_count(r.usage.cache_read_tokens)
    return f"{did} ({r.effort.value} effort; {read} prompt tokens read from the cache)"


@app.command()
def record(
    suite: Annotated[str, typer.Argument(help="A suite name (e.g. gateway) or module:function")],
    yes: Annotated[bool, typer.Option("--yes", help="Don't ask before spending")] = False,
    missing_only: Annotated[
        bool,
        typer.Option(
            "--missing-only",
            help="Replay what is recorded; send (and pay for) only requests with no recording",
        ),
    ] = False,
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
    gateway = open_gateway(settings, suite=folder_name, cfg=cfg, missing_only=missing_only)
    run_id = f"record-{folder_name}-{new_id()[:8]}"
    results = run(gateway, run_id)
    total = 0.0
    for r in results:
        total += r.cost_usd
        typer.echo(
            f"  {r.prompt_name} v{r.prompt_version} on {r.model}: {result_status(r)},"
            f" ${r.cost_usd:.4f}"
        )
    written = sorted(folder.glob("*.json")) if folder.exists() else []
    typer.echo(f"{len(results)} calls, ${total:.4f}; {len(written)} recordings in {folder}")
    if isinstance(gateway.transport, FillMissingTransport):
        typer.echo(f"{gateway.transport.sent} sent; the rest replayed from recordings")
