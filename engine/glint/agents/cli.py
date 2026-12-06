"""`glint fund run` (WT-33): the agent room from the terminal. Registered by fund/cli.py.

glint fund run                         one run over the fund's saved screens (costs money)
glint fund run --ticker ADBE           one debate on one name (costs money)
glint fund run --show ID               a debate: turns, limit checks, decision, cost
glint fund run --approve ID [--size 5] [--reason TEXT]
                                       approve (size in percent of NAV; default: the PM's size)
glint fund run --reject ID [--reason TEXT]

Paper only (principle 14): an approved trade is a paper order that fills at the next close.
Every number printed comes from the stored rows; the CLI computes nothing.
"""

from contextlib import closing
from pathlib import Path
from typing import Annotated, Any

import duckdb
import typer
from rich.console import Console

from glint.agents import store
from glint.agents.debate import (
    DecisionError,
    NoReportError,
    Room,
    decide,
    start_and_run,
    terms,
)
from glint.agents.runner import run
from glint.api.build import build_db_path, connect_read_only, read_pointer
from glint.api.search import SearchIndex
from glint.contracts.enums import DecisionOutcome
from glint.contracts.room import ProposalRequest
from glint.core.paths import Paths
from glint.core.settings import get_settings
from glint.fund.clock import SystemClock
from glint.fund.prices import PriceBook
from glint.llm import format as fmt
from glint.llm.gateway import open_gateway
from glint.user.db import UserDatabase

console = Console()
run_app = typer.Typer(
    help="One agent-room run over the fund's saved screens (WT-33). Paper only; costs money.",
    no_args_is_help=False,
)


def _open(db: Path | None) -> tuple[duckdb.DuckDBPyConnection, Room]:
    settings = get_settings()
    paths = Paths.from_settings(settings)
    if db is not None:
        con = connect_read_only(db)
        row = con.execute("SELECT value FROM build_meta WHERE key = 'build_id'").fetchone()
        build_id = str(row[0]) if row else db.stem
    else:
        pointer = read_pointer(paths)
        if pointer is None:
            console.print("[red]error:[/red] no build yet: run `glint refresh`")
            raise typer.Exit(1)
        con = connect_read_only(build_db_path(pointer, paths))
        build_id = pointer.build_id
    prices = PriceBook.from_build(con, build_id)
    if not prices.calendar:
        console.print(f"[red]error:[/red] build {build_id} has no {prices.benchmark} bars")
        raise typer.Exit(1)
    user_db = UserDatabase(paths.user_db)
    index = SearchIndex.from_connection(con)
    room = Room(
        user_db=user_db,
        prices=prices,
        gateway=open_gateway(settings, user_db=user_db),
        clock=SystemClock(prices.calendar),
        tickers=lambda t: index.lookup(t) is not None,
    )
    return con, room


def _size(x: float | None) -> str:
    return "—" if x is None else fmt.format_frac(x)


def _turn_line(t: store.StoredTurn) -> str:
    turn = t.turn
    head = (
        f"[bold]{turn.order}. {turn.agent.value}[/bold] · {turn.model}"
        f" · prompt {turn.prompt_version}"
    )
    if turn.withheld:
        why = t.inputs.get("withheld_because") or "not grounded"
        reasons = "; ".join(t.inputs.get("grounding_reasons") or [])
        return f"{head} · [red]withheld[/red] ({why}){': ' + reasons if reasons else ''}"
    out: dict[str, Any] = turn.output or {}
    if turn.agent.value == "analyst":
        body = (
            f"{out['action']} to {_size(out['size'])}"
            f" · conviction {fmt.format_score(out['conviction'])}"
            f" (the agent's choice) · review in {out['review_horizon_days']} days\n"
            f"   thesis: {out['thesis']}\n   variant view: {out['variant_view']}"
        )
    elif turn.agent.value == "risk":
        concerns = "".join(f"\n   - {c}" for c in out["concerns"]) or "\n   (no concerns)"
        body = f"accepts up to {_size(out['max_size'])}{concerns}\n   {out['reasons']}"
    else:
        body = f"{out['outcome']} at {_size(out['size'])}\n   {out['reasons']}"
    return f"{head} · grounded\n   {body}"


def show(rec: store.DebateRecord, cost: float) -> None:
    p = rec.proposal
    console.print(
        f"[bold]Debate {p.id}[/bold] · {p.ticker} · {rec.status.value} · opened at"
        f" {_size(p.size)} · model cost ${cost:.4f}"
    )
    for item in sorted(
        [("t", t.turn.created_at, t) for t in rec.turns]
        + [("c", c.created_at, c) for c in rec.checks],
        key=lambda x: x[1],
    ):
        if item[0] == "t":
            assert isinstance(item[2], store.StoredTurn)
            console.print(_turn_line(item[2]))
        else:
            assert isinstance(item[2], store.StoredCheck)
            c = item[2].check
            verdict = "[green]passed[/green]" if c.passed else "[yellow]cut[/yellow]"
            console.print(
                f"[bold]limit check[/bold] ({c.stage.value}, mandate v{c.mandate_version}) ·"
                f" {verdict} · largest passing size {_size(c.max_size)}"
            )
            for r in c.results:
                if not r.passed:
                    console.print(f"   ✗ {r.sentence}")
    if rec.decision is not None:
        d = rec.decision.decision
        console.print(
            f"[bold]decision[/bold] · {d.outcome.value} by {d.actor} ({d.mode.value}) at"
            f" {_size(d.size)} · exit triggers {', '.join(d.exit_triggers) or '—'}"
        )
        if d.reason:
            console.print(f"   {d.reason}")
    elif rec.status.value == "awaiting_decision":
        t = terms(rec)
        pm = "rejects" if t.pm_size is None else f"proposes {_size(t.pm_size)}"
        console.print(
            f"[bold]awaiting your decision[/bold] · checked size {_size(t.checked)} · the PM {pm}"
            f"\n   glint fund run --approve {p.id} [--size N]   ·   glint fund run --reject {p.id}"
        )


def _show_id(room: Room, debate_id: str) -> None:
    with closing(room.connect()) as con:
        try:
            rec = store.read(con, room.owner_id, debate_id)
        except store.DebateNotFoundError as exc:
            console.print(f"[red]error:[/red] {exc.message}")
            raise typer.Exit(1) from exc
        cost = store.debate_cost(con, room.owner_id, debate_id)
    show(rec, cost)


@run_app.callback(invoke_without_command=True)
def main(
    *,
    ticker: Annotated[str | None, typer.Option(help="Debate one name instead of the run")] = None,
    show_id: Annotated[str | None, typer.Option("--show", help="Show a debate")] = None,
    approve: Annotated[str | None, typer.Option(help="Approve this debate")] = None,
    reject: Annotated[str | None, typer.Option(help="Reject this debate")] = None,
    size: Annotated[
        float | None, typer.Option(help="Approval size, percent of NAV (default: the PM's)")
    ] = None,
    reason: Annotated[str | None, typer.Option(help="Why (stored with the decision)")] = None,
    db: Annotated[
        Path | None, typer.Option(help="A build file instead of the current build")
    ] = None,
) -> None:
    """One agent-room run over the fund's saved screens. Paper only."""
    con, room = _open(db)
    try:
        if show_id:
            _show_id(room, show_id)
        elif approve or reject:
            debate_id = approve or reject
            assert debate_id is not None
            outcome = DecisionOutcome.APPROVE if approve else DecisionOutcome.REJECT
            try:
                decide(
                    room, debate_id, outcome,
                    size=None if size is None else size / 100, reason=reason,
                )  # fmt: skip
            except (DecisionError, store.DebateNotFoundError) as exc:
                console.print(f"[red]error:[/red] {exc.message}")
                raise typer.Exit(1) from exc
            _show_id(room, debate_id)
            if approve:
                console.print("The order fills at the next session's close (`glint fund replay`).")
        elif ticker:
            try:
                rec = start_and_run(room, ProposalRequest(ticker=ticker))
            except (NoReportError, store.RoomError) as exc:
                console.print(f"[red]error:[/red] {exc.message}")
                raise typer.Exit(1) from exc
            _show_id(room, rec.proposal.id)
        else:
            result = run(room, con)
            console.print(
                f"[bold]Run {result.run_id}[/bold] · session {result.session} ·"
                f" {len(result.debates)} debate(s) · model cost ${result.cost_usd:.4f}"
            )
            for name, why in result.skipped:
                console.print(f"   skipped {name}: {why}")
            if result.stopped:
                console.print(f"   stopped: {result.stopped}")
            for rec in result.debates:
                console.print()
                _show_id(room, rec.proposal.id)
    finally:
        con.close()
