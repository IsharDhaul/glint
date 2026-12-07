"""`glint pitch TICKER [--long|--short] [--pptx FILE]` (WT-32).

Makes a plain pitch from the ticker's latest stored research report (run `glint research TICKER`
first), stores it, prints each slide's lines and optionally writes the PowerPoint deck. No model
is called: sections have the report's figures and no prose yet.
"""

from contextlib import closing
from pathlib import Path

import typer
from rich.console import Console

from glint.api.build import build_db_path, connect_read_only, read_pointer
from glint.api.search import SearchIndex
from glint.contracts.enums import Direction
from glint.core.log import configure_logging
from glint.core.paths import Paths
from glint.core.settings import get_settings
from glint.fund.prices import PriceBook
from glint.pitch import service
from glint.pitch.deck import build_deck, side, slide_lines
from glint.research.store import get_digest, get_report, latest_report
from glint.user.db import UserDatabase

app = typer.Typer(
    help="Pitch from the research report, with a PowerPoint export",
    context_settings={"allow_interspersed_args": True},
)
console = Console(highlight=False)


def _fail(message: str) -> typer.Exit:
    console.print(f"[red]error:[/red] {message}")
    return typer.Exit(1)


@app.callback(invoke_without_command=True)
def pitch(
    ticker: str = typer.Argument(..., help="Ticker, e.g. ADBE."),
    short: bool = typer.Option(
        False, "--short", help="A short pitch (the v1 fund can't act on it)."
    ),
    long: bool = typer.Option(False, "--long", help="A long pitch (the default)."),
    pptx: Path | None = typer.Option(None, "--pptx", help="Write the deck to this file."),
) -> None:
    configure_logging()
    if short and long:
        raise _fail("choose --long or --short, not both")
    paths = Paths.from_settings(get_settings())
    pointer = read_pointer(paths)
    if pointer is None:
        raise _fail("no build yet: run `glint refresh`")
    build = connect_read_only(build_db_path(pointer, paths))
    found = SearchIndex.from_connection(build).lookup(ticker.strip().upper())
    if found is None:
        raise _fail(f"no company with ticker {ticker!r} in this build")
    user_db = UserDatabase(paths.user_db)
    owner = user_db.ensure().id
    with closing(user_db.connect()) as con:
        report = latest_report(con, owner, found[0].cik)
        if report is None:
            raise _fail(f"no research report for {found[1]} yet: run `glint research {found[1]}`")
        made = service.make_pitch(
            con, owner, report.id, Direction.SHORT if short else Direction.LONG,
            prices=PriceBook.from_build(build, pointer.build_id),
        )  # fmt: skip
        full, digest = get_report(con, owner, report.id), get_digest(con, owner, report.id)
    assert full is not None and digest is not None
    head = f"[bold]{side(made.direction)} {made.ticker}[/bold]"
    console.print(f"{head} [dim]pitch {made.id} · report {report.id}[/dim]")
    console.print("[yellow]No narrative:[/yellow] pitches are made without a model for now.")
    lines = slide_lines(made, full, digest)
    for s in made.sections:
        console.print(f"\n[bold]{s.title}[/bold]")
        for line in lines[s.key] or ["(no figures in the report for this slide)"]:
            console.print(f"  {line}")
    if pptx is not None:
        pptx.write_bytes(build_deck(made, full, digest))
        console.print(f"\nDeck written to {pptx}")
