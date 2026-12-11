"""`glint fund run` (WT-33) and `glint fund review` (WT-66): the agent room from the terminal.
Registered by fund/cli.py.

glint fund review [--dry-run]          review the holdings that are due, hold by default (costs
                                       money); --dry-run lists what is due and why, no model call
glint fund run                         one run over the fund's saved screens (costs money)
glint fund run --ticker ADBE           one debate on one name (costs money)
glint fund run --show ID               a debate: turns, limit checks, decision, cost
glint fund run --approve ID [--size 5] [--reason TEXT]
                                       approve (size in percent of NAV; default: the PM's size)
glint fund run --reject ID [--reason TEXT]

Paper only (principle 14): an approved trade is a paper order that fills at the next close.
Every number printed comes from the stored rows; the CLI computes nothing. An agent's
probability, upside, downside and conviction are printed as its choices, never as facts.
"""

from contextlib import closing
from pathlib import Path
from typing import Annotated, Any

import duckdb
import typer
from rich.console import Console

from glint.agents import store
from glint.agents import triggers as tr
from glint.agents.debate import (
    DecisionError,
    NoReportError,
    Room,
    decide,
    review_thresholds,
    start_and_run,
    terms,
)
from glint.agents.runner import ReportMaker, ReviewRun, SecEvidence, review_run, run
from glint.api.build import build_db_path, connect_read_only, read_pointer
from glint.api.search import SearchIndex
from glint.contracts.enums import DebateKind, DebateStatus, DecisionOutcome, NoActionReason
from glint.contracts.room import AgentTurn, ProposalRequest
from glint.core.paths import Paths
from glint.core.settings import get_settings
from glint.fund.clock import SystemClock
from glint.fund.prices import PriceBook
from glint.llm import format as fmt
from glint.llm.gateway import make_batch_transport, open_gateway
from glint.research.service import report_on_build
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


def _turn_line(t: store.StoredTurn, *, review: bool = False, revision: bool = False) -> str:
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
        body = _analyst_body(turn, out, review=review, revision=revision)
    elif turn.agent.value == "risk":
        concerns = "".join(f"\n   - {c}" for c in out["concerns"]) or "\n   (no concerns)"
        body = f"accepts up to {_size(out['max_size'])}{concerns}\n   {out['reasons']}"
    else:
        body = f"{out['outcome']} at {_size(out['size'])}\n   {out['reasons']}"
    return f"{head} · grounded\n   {body}"


def _frac(x: float | None) -> str:
    return "—" if x is None else fmt.format_frac(x)


UNCHECKED = "the threshold applies to the first proposal"
"""Beside a revision's p_thesis: code didn't compare it with `abstain.min_p_thesis` (2026-12-11)."""


def unchecked_revision(turn: AgentTurn, *, review: bool, revision: bool) -> bool:
    """A proposal debate's revision that code did not compare with the threshold. A revision
    forced to no action with the threshold named was stored under WT-64's first rule, when
    revisions were compared: it is shown as it was decided."""
    if review or not revision:
        return False
    na = turn.no_action
    return not (na is not None and na.forced and na.min_p_thesis is not None)


def _analyst_body(
    turn: AgentTurn, out: dict[str, Any], *, review: bool = False, revision: bool = False
) -> str:
    """An analyst turn: a proposal with its choices, or no action with its reason (in a holding
    review: a hold). Everything comes from the stored turn; a field a turn doesn't have (stored
    before WT-64) isn't printed. A revision's p_thesis says the threshold wasn't compared with it
    (`unchecked_revision`): never shown as a pass."""
    lines: list[str] = []
    na = turn.no_action
    stays = "hold" if review else "no action"
    checks: list[dict[str, Any]] = out.get("criteria") or []
    for c in checks:  # a review: the last decision's kill criteria, checked against what is new
        shown = ", ".join(str(x) for x in c.get("shown_by", []))
        status = str(c.get("status")).replace("_", " ")
        lines.append(
            f"kill criterion {c.get('criterion')}: {status}{' (' + shown + ')' if shown else ''}"
        )
    if na is not None and not na.forced:
        head = f"{stays} ({na.reason.value})"
        if turn.p_thesis is not None:
            head += f" · p_thesis {_frac(turn.p_thesis)} (the agent's estimate, not a fact)"
            if unchecked_revision(turn, review=review, revision=revision):
                head += f"; {UNCHECKED}"
        for label, key in (("what's new", "whats_new"), ("why", "explanation")):
            if out.get(key):
                lines.append(f"{label}: {out[key]}")
    else:
        head = (
            f"{out['action']} to {_size(out['size'])}"
            f" · conviction {fmt.format_score(out['conviction'])}"
            f" (the agent's choice) · review in {out['review_horizon_days']} days"
        )
        if turn.p_thesis is not None:
            prob = f"p_thesis {_frac(turn.p_thesis)} (the agent's estimate, not a fact)"
            if unchecked_revision(turn, review=review, revision=revision):
                prob = (
                    f"p_thesis revised to {_frac(turn.p_thesis)} (the agent's estimate, not a"
                    f" fact); {UNCHECKED}"
                )
            lines.append(
                f"{prob} · upside {_frac(turn.upside)} · downside {_frac(turn.downside)}"
                " (the agent's choices)"
            )
        for label, key in (
            ("what's new", "whats_new"), ("thesis", "thesis"), ("variant view", "variant_view"),
            ("valuation", "valuation"), ("case against", "case_against"),
        ):  # fmt: skip
            if out.get(key):
                lines.append(f"{label}: {out[key]}")
        for k in turn.kill_criteria or []:
            what = k.trigger if k.trigger is not None else k.condition
            checked = (
                "code evaluates it if the decision keeps this trigger"
                if k.trigger is not None
                else "the next review reads it"
            )
            lines.append(f"kill criterion: {what} ({checked})")
    for u in turn.key_unknowns or []:
        lines.append(f"key unknown: {u.question} → resolved by: {u.resolved_by}")
    if turn.cited_evidence:
        lines.append(f"cites evidence: {', '.join(turn.cited_evidence)}")
    if na is not None and na.forced:
        lines.append(f"[yellow]{stays} ({na.reason.value})[/yellow]: {na.explanation}")
    return head + "".join(f"\n   {line}" for line in lines)


def show(rec: store.DebateRecord, cost: float) -> None:
    p = rec.proposal
    review = rec.kind is DebateKind.REVIEW
    console.print(
        f"[bold]{'Review' if review else 'Debate'} {p.id}[/bold] · {p.ticker} ·"
        f" {rec.status.value} · opened at {_size(p.size)} · model cost ${cost:.4f}"
    )
    for trigger in rec.triggers:
        console.print(f"   due ({trigger.kind.value}): {trigger.detail}")
    analyst = 0
    for item in sorted(
        [("t", t.turn.created_at, t) for t in rec.turns]
        + [("c", c.created_at, c) for c in rec.checks],
        key=lambda x: x[1],
    ):
        if item[0] == "t":
            assert isinstance(item[2], store.StoredTurn)
            console.print(_turn_line(item[2], review=review, revision=analyst > 0))
            analyst += item[2].turn.agent.value == "analyst"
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
    elif rec.status is DebateStatus.NO_ACTION:
        ended = next(t.turn for t in rec.turns if t.turn.no_action is not None)
        na = ended.no_action
        assert na is not None
        if not na.forced:
            who = "the analyst's answer"
        elif na.reason is NoActionReason.NO_NEW_EVIDENCE:
            who = "forced by code: the trade cited nothing newer than the last look"
        elif ended.p_thesis is None:
            who = "forced by code: no p_thesis to compare"
        elif review:
            who = "forced by code: the add's p_thesis below abstain.min_p_thesis"
        else:
            who = "forced by code: the first proposal's p_thesis below abstain.min_p_thesis"
        console.print(
            f"[bold]{'hold' if review else 'no action'}[/bold] · {na.reason.value} · {who}"
            " · no limit check, no order"
        )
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


# --- glint fund review (WT-66) --------------------------------------------------------------------

review_app = typer.Typer(
    help="Review the fund's holdings that are due: hold by default (WT-66). Paper only; costs"
    " money unless --dry-run.",
    no_args_is_help=False,
)


def _synthetic(con: duckdb.DuckDBPyConnection) -> bool:
    row = con.execute("SELECT value FROM build_meta WHERE key = 'synthetic'").fetchone()
    return row is not None and str(row[0]) == "true"


def _review_tools(con: duckdb.DuckDBPyConnection, room: Room) -> ReportMaker:
    """Give the room WT-65's evidence, and return what makes a holding's plain report on the
    current build: a review reads the digest, and a build made since the last report has none."""
    settings = get_settings()
    paths = Paths.from_settings(settings)
    index = SearchIndex.from_connection(con)
    room.evidence = SecEvidence(paths=paths, prices=room.prices, labeller=room.gateway)
    synthetic = _synthetic(con)

    def make_report(ticker: str) -> None:
        report_on_build(
            con, ticker, build_id=room.prices.build_id, synthetic=synthetic, index=index,
            paths=paths, user_db=room.user_db, gateway=None, no_llm=True,
        )  # fmt: skip

    return make_report


def _due_lines(d: tr.Due) -> None:
    look = "its last review" if d.reviewed else "the decision that last traded it"
    console.print(
        f"[bold]{d.ticker}[/bold] · {_size(d.weight)} of NAV · last look {d.last_look} ({look})"
    )
    for t in d.triggers:
        console.print(f"   • {t.kind.value}: {t.detail}")
    for note in d.notes:
        console.print(f"   [dim]note: {note}[/dim]")


def show_review_run(result: ReviewRun, cap: int) -> None:
    """What was due and why. Every figure is code's, from the ledger, the build and the SEC
    index; nothing here comes from a model."""
    how = "dry run: no model call, nothing written" if result.dry_run else f"run {result.run_id}"
    console.print(f"[bold]Holding reviews[/bold] · session {result.session} · {how}")
    for note in result.notes:
        console.print(f"   [dim]note: {note}[/dim]")
    verb = "would run" if result.dry_run else "ran"
    console.print(
        f"Due: {len(result.due)} ({verb}, in this order) · left for the next session:"
        f" {len(result.deferred)} (at most {cap} a session) · not due: {len(result.quiet)}"
    )
    for d in result.due:
        _due_lines(d)
    if result.deferred:
        console.print("[bold]Left for the next session[/bold]")
        for d in result.deferred:
            _due_lines(d)
    if result.quiet:
        console.print("[bold]Not due[/bold] (no trigger, no cost)")
        for d in result.quiet:
            _due_lines(d)
    for name, why in result.skipped:
        console.print(f"   skipped {name}: {why}")
    if result.stopped:
        console.print(f"   stopped: {result.stopped}")


@review_app.callback(invoke_without_command=True)
def review_main(
    *,
    dry_run: Annotated[
        bool,
        typer.Option("--dry-run", help="List what is due and why: no model call, nothing written"),
    ] = False,
    db: Annotated[
        Path | None, typer.Option(help="A build file instead of the current build")
    ] = None,
    batch: Annotated[
        bool,
        typer.Option(
            "--batch",
            help="Send the analysts' turns as one Message Batch at half price and wait for it"
            " (until batch.deadline, New York time); for the scheduled run after the refresh",
        ),
    ] = False,
) -> None:
    """Review every holding that is due. Hold is the default; a trade stops at your decision."""
    con, room = _open(db)
    try:
        make_report = _review_tools(con, room)
        transport = make_batch_transport(room.gateway.cfg, None) if batch and not dry_run else None
        try:
            result = review_run(room, dry_run=dry_run, make_report=make_report, batch=transport)
            cap = review_thresholds(room.config).max_per_session
        except store.RoomError as exc:
            console.print(f"[red]error:[/red] {exc.message}")
            raise typer.Exit(1) from exc
        show_review_run(result, cap)
        if dry_run:
            return
        console.print(f"model cost ${result.cost_usd:.4f}")
        for rec in result.debates:
            console.print()
            _show_id(room, rec.proposal.id)
    finally:
        con.close()
