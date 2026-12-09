"""`glint fund scorecard [--json]` (WT-63): the fund against SPY and its shadow books.

Reads only: `user.sqlite` is opened read-only after the usual open has migrated it. No model
call. Shadow books are not backtests (PLAN.md §9.2).
"""

from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console
from rich.table import Table

from glint.api.build import build_db_path, connect_read_only, read_pointer
from glint.contracts.fund import Scorecard, ScoreValue
from glint.core.paths import Paths
from glint.fund import store
from glint.fund.prices import PriceBook
from glint.scorecard import read
from glint.scorecard.build import scorecard
from glint.user.db import UserDatabase

app = typer.Typer(
    help="The fund against SPY, the equal-weight screen and screen-only rules (shadow books).",
    no_args_is_help=False,
)
console = Console()


def _fmt(v: ScoreValue, *, signed: bool = True) -> str:
    """A value in its unit; a null as — (missing) or n/m (not meaningful). `signed`: a return
    carries its sign; a rate (turnover, volatility, a share) doesn't."""
    if v.value is None:
        assert v.note is not None
        return "n/m" if v.note.code.value == "NEGATIVE_DENOMINATOR" else "—"
    match v.unit:
        case "frac":
            return f"{v.value:+.3%}" if signed else f"{v.value:.2%}"
        case "usd":
            return f"${v.value:,.2f}"
        case "sessions":
            return f"{v.value:.1f}"
        case "count":
            return f"{v.value:.0f}"
        case _:
            return f"{v.value:.2f}"


def _plain(text: str) -> None:
    """Print text that carries user-written names (a screen's name) as text: Rich would read
    "[quality]" in a name as markup and drop it, or fail on "[/x]"."""
    console.print(text, markup=False, highlight=False)


def load(db: Path | None = None) -> tuple[Scorecard, str] | None:
    """(the owner's scorecard, build id) on the current build (or `db`); None with no fund."""
    paths = Paths.from_settings()
    if db is None:
        pointer = read_pointer(paths)
        if pointer is None:
            console.print("[red]error:[/red] no build yet: run `glint refresh`")
            raise typer.Exit(1)
        db = build_db_path(pointer, paths)
    bcon = connect_read_only(db)
    row = bcon.execute("SELECT value FROM build_meta WHERE key = 'build_id'").fetchone()
    prices = PriceBook.from_build(bcon, str(row[0]) if row else db.stem)
    user = UserDatabase(paths.user_db)
    owner = user.ensure()  # the usual open: creates and migrates; the scorecard itself only reads
    con = read.read_only(user.path)
    try:
        fund = store.current(con, owner.id)
        if fund is None:
            return None
        return scorecard(con, owner.id, fund, prices), prices.build_id
    finally:
        con.close()
        bcon.close()


def render(card: Scorecard, build_id: str) -> None:
    console.print(
        f"Scorecard · inception {card.inception} · latest session {card.session} ·"
        f" {card.sessions} sessions, {card.days} days · build {build_id} · price return only"
    )
    books = Table(title="Books (every book but the fund is a shadow book, not a backtest)")
    for col in ("Book", "Start", "Value", "Return", "vs SPY", "Vol", "Sharpe (± s.e.)",
                "Sortino", "Max DD", "Turnover/wk", "Names"):  # fmt: skip
        books.add_column(col, justify="left" if col == "Book" else "right")
    for b in card.books:
        sharpe = _fmt(b.sharpe)
        if b.sharpe.value is not None and b.sharpe_standard_error.value is not None:
            sharpe += f" ± {b.sharpe_standard_error.value:.2f}"
        idle = b.total_return.value is None
        books.add_row(
            b.label,
            str(b.start or "—"),
            "—" if idle or not b.points else f"{b.points[-1].value:,.2f}",
            _fmt(b.total_return),
            _fmt(b.excess_return_vs_spy),
            _fmt(b.volatility, signed=False),
            sharpe,
            _fmt(b.sortino),
            _fmt(b.max_drawdown),
            _fmt(b.weekly_turnover, signed=False),
            str(len(b.holdings)),
        )
    console.print(books)
    for b in card.books:
        if b.total_return.value is None and b.total_return.note is not None:
            _plain(f"  {b.label}: — {b.total_return.note.message}")
        for u in b.runs:
            _plain(
                f"  {b.label}: followed {u.screen_name} run of {u.run_at:%Y-%m-%d %H:%M}Z"
                f" (build {u.build_id}) from {u.first_session} to {u.last_session},"
                f" {u.carried_forward} carried forward, {'ranked' if u.ranked else 'no ranks'}"
            )
        if b.holdings:
            names = ", ".join(
                h.ticker
                + (f" {h.weight:.1%}" if h.weight is not None else "")
                + (f" (rank {h.rank})" if h.rank is not None else "")
                for h in b.holdings[:12]
            )
            more = f" … and {len(b.holdings) - 12} more" if len(b.holdings) > 12 else ""
            _plain(f"  {b.label} holds: {names}{more}")

    p = card.process
    debates = ", ".join(f"{k} {n}" for k, n in p.debates.items() if n) or "none"
    console.print(
        f"\nProcess · debates: {debates} · decisions {p.decisions} · orders the checker cut"
        f" {_fmt(p.orders_cut)} · withheld turns {_fmt(p.withheld_turn_rate, signed=False)}"
        f" · average holding {_fmt(p.average_holding_sessions)} sessions"
    )
    months = ", ".join(f"{m.month} ${m.cost_usd:,.2f} ({m.calls} calls)" for m in p.cost_by_month)
    console.print(
        f"Cost · total {_fmt(p.cost_total)} · per decision {_fmt(p.cost_per_decision)}"
        f" · by month: {months or 'none'}"
    )

    c = card.calibration
    console.print(
        f"\nCalibration at {c.horizon_days} days · {c.label} · {c.matured} matured"
        f" decision{'' if c.matured == 1 else 's'}"
    )
    for k in c.buckets:
        console.print(
            f"  {k.low:.2f}–{k.high:.2f}: {k.beat_spy} of {k.matured} beat SPY"
            f" ({_fmt(k.share_beat_spy, signed=False)})"
        )
    if c.brier is not None and c.brier_always_half is not None:
        console.print(f"  Brier {_fmt(c.brier)} against {_fmt(c.brier_always_half)} for always 0.5")

    console.print("\nNotices")
    for n in card.notices:
        where = f" ({n.book.value})" if n.book else ""
        _plain(f"  {n.code.value}{where}: {n.message}")


@app.callback(invoke_without_command=True)
def main(
    *,
    as_json: Annotated[bool, typer.Option("--json", help="The API's JSON body")] = False,
    db: Annotated[
        Path | None, typer.Option(help="A build file instead of the current build")
    ] = None,
) -> None:
    found = load(db)
    if found is None:
        console.print("No fund yet: start one with `glint fund init`.")
        raise typer.Exit(1)
    card, build_id = found
    if as_json:
        typer.echo(card.model_dump_json(indent=2))
        return
    render(card, build_id)
