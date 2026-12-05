"""`glint valuation TICKER [--dcf growth=8 discount=9 terminal=3 years=10] [--db PATH]` (WT-25).

Prints the DCF inputs with their sources, the DCF on the assumptions given (percent on the command
line; config defaults for any left out), the growth today's price implies, and comps. Reads the
build only: the CLI stores nothing (the API stores each DCF it's asked for).
"""

from pathlib import Path

import duckdb
import typer
from rich.console import Console
from rich.table import Table

from glint.api.build import build_db_path, connect_read_only, read_pointer
from glint.contracts.api import CellNote
from glint.contracts.config import load_valuation
from glint.contracts.enums import NOTE_DISPLAY, AssumptionSetter, Unit
from glint.contracts.metrics import load_registry
from glint.contracts.valuation import CompsResponse, DcfAssumptions, DcfResponse
from glint.core.paths import Paths
from glint.metrics.explain import fmt_value
from glint.universe.tickers import canonical_symbol
from glint.valuation.comps import build_comps
from glint.valuation.service import AssumptionError, build_dcf, defaults

app = typer.Typer(
    help="Valuation: comps, DCF and reverse DCF from the build",
    context_settings={"allow_interspersed_args": True},
)
console = Console()

KEYS = {
    "growth": "growth",
    "discount": "discount_rate",
    "discount_rate": "discount_rate",
    "terminal": "terminal_growth",
    "terminal_growth": "terminal_growth",
    "years": "years",
}


def parse_assumptions(pairs: list[str], base: DcfAssumptions) -> DcfAssumptions:
    """`growth=8 discount=9 terminal=3 years=10` (percent, years whole) over `base`."""
    update: dict[str, float | int] = {}
    for pair in pairs:
        key, sep, raw = pair.partition("=")
        field = KEYS.get(key.strip().lower())
        if not sep or field is None:
            raise typer.BadParameter(
                f"{pair!r}: expected growth=, discount=, terminal= or years="
                " (percent, e.g. growth=8)"
            )
        try:
            value = float(raw)
        except ValueError:
            raise typer.BadParameter(f"{pair!r}: {raw!r} is not a number") from None
        if field == "years":
            if value != int(value):
                raise typer.BadParameter(f"{pair!r}: years must be a whole number")
            update[field] = int(value)
        else:
            update[field] = value / 100
    return base.model_copy(update=update)


def _open(db: Path | None) -> duckdb.DuckDBPyConnection:
    if db is not None:
        return connect_read_only(db)
    paths = Paths.from_settings()
    pointer = read_pointer(paths)
    if pointer is None:
        console.print("[red]error:[/red] no build yet: pass --db or run `glint refresh`")
        raise typer.Exit(1)
    return connect_read_only(build_db_path(pointer, paths))


def _note(n: CellNote | None) -> str:
    return "" if n is None else f"{NOTE_DISPLAY[n.code].value} {n.code.value}: {n.message}"


def _money(x: float | None) -> str:
    return "—" if x is None else f"${x:,.2f}"


def show_dcf(r: DcfResponse) -> None:
    t = Table(title=f"{r.ticker}: DCF inputs (from the build)")
    for col in ("input", "value", "period end", "source", "accession", "note"):
        t.add_column(col, justify="right" if col == "value" else "left", overflow="fold")
    for i in r.inputs:
        value = _money(i.value) if i.name == "price" else fmt_value(i.value, i.unit)
        t.add_row(i.name, value, str(i.period_end or "—"), i.source, i.accession or "—",
                  _note(i.note))  # fmt: skip
    console.print(t)
    a = r.assumptions
    console.print(
        f"[bold]Assumptions[/bold] (choices, set by {r.set_by.value}): growth {a.growth:.2%} a "
        f"year for {a.years} years, discount rate {a.discount_rate:.2%}, terminal growth "
        f"{a.terminal_growth:.2%}"
    )
    res = r.result
    price = next((i.value for i in r.inputs if i.name == "price"), None)
    console.print(f"[bold]Value per share:[/bold] {_money(res.value_per_share)}"
                  f"   (price {_money(price)})")  # fmt: skip
    console.print(f"[bold]Terminal value's share of the total:[/bold] "
                  f"{fmt_value(res.terminal_share, Unit.FRAC)}")  # fmt: skip
    implied = fmt_value(res.implied_growth, Unit.FRAC)
    console.print(f"[bold]Growth today's price implies[/bold] (reverse DCF, same discount, "
                  f"terminal and years): {implied} a year")  # fmt: skip
    if res.note is not None:
        console.print(f"[yellow]{_note(res.note)}[/yellow]")


def show_comps(r: CompsResponse) -> None:
    console.print(f"[bold]Peers:[/bold] {r.peer_rule}")
    if r.fallback is not None:
        console.print(f"[yellow]{_note(r.fallback)}[/yellow]")
    reg = load_registry()
    t = Table(title=f"{r.ticker}: comps")
    for col in ("metric", r.ticker, "peer median", "percentile", "peers used", "note"):
        t.add_column(col, justify="left" if col in ("metric", "note") else "right")
    for m in r.metrics:
        d = reg.get(m.metric_id)
        unit = d.unit if d else None
        pct = "—" if m.percentile is None else f"{m.percentile:.0%}"
        t.add_row(m.metric_id, fmt_value(m.company_value, unit), fmt_value(m.median, unit), pct,
                  str(m.peer_count), _note(m.note))  # fmt: skip
    console.print(t)
    names = ", ".join(p.ticker for p in r.peers[:15]) + (" …" if len(r.peers) > 15 else "")
    console.print(f"Peers ({len(r.peers)}): {names}")
    for p in r.peers:
        if p.excluded_from_medians:
            console.print(f"  {p.ticker}: left out of {', '.join(p.excluded_from_medians)} "
                          "(EXTREME_VALUE)")  # fmt: skip


@app.callback(invoke_without_command=True)
def valuation(
    args: list[str] = typer.Argument(..., help="TICKER, then key=value pairs for --dcf"),
    *,
    dcf: bool = typer.Option(
        False, "--dcf", help="Set assumptions: growth=8 discount=9 terminal=3 years=10 (percent)."
    ),
    comps: bool = typer.Option(True, "--comps/--no-comps", help="Show comps."),
    db: Path | None = typer.Option(None, "--db", help="Build DuckDB (default: current build)."),
) -> None:
    """DCF inputs with sources, a DCF and reverse DCF, and comps for TICKER. Educational tool.
    Not investment advice."""
    ticker, pairs = args[0], args[1:]
    if pairs and not dcf:
        raise typer.BadParameter("assumptions need --dcf: glint valuation ADBE --dcf growth=8")
    cfg = load_valuation()
    base = defaults(cfg.dcf)
    assumptions = parse_assumptions(pairs, base) if dcf else base
    set_by = AssumptionSetter.PERSON if dcf and pairs else AssumptionSetter.DEFAULT
    with _open(db) as con:
        sym = canonical_symbol(ticker)
        hit = con.execute(
            "SELECT cik FROM companies WHERE list_contains(tickers, ?) ORDER BY cik", [sym]
        ).fetchone()
        if hit is None:
            console.print(f"[yellow]{sym} is not in this build.[/yellow]")
            raise typer.Exit(1)
        meta = con.execute("SELECT value FROM build_meta WHERE key = 'build_id'").fetchone()
        build_id = meta[0] if meta else None
        try:
            r = build_dcf(con.cursor(), hit[0], assumptions=assumptions, set_by=set_by,
                          cfg=cfg.dcf, build_id=build_id)  # fmt: skip
        except AssumptionError as exc:
            for p in exc.problems:
                console.print(f"[red]error:[/red] {p}")
            raise typer.Exit(2) from None
        console.print(f"build {build_id}")
        show_dcf(r)
        if comps:
            show_comps(build_comps(con.cursor(), hit[0], cfg.peers, load_registry(), build_id))
    console.print("[dim]Educational tool. Not investment advice.[/dim]")
