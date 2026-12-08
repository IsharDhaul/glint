"""`glint pitch TICKER [--long|--short] [--no-llm] [--pptx FILE]` (WT-32, words WT-54).

Makes a pitch from the ticker's latest stored research report (run `glint research TICKER`
first), stores it, prints each slide's words and lines and optionally writes the PowerPoint deck.
The model writes five sections' words through the gateway (about $0.04); a section whose words
fail Glint's checks, or that can't reach the model (no key, a budget spent), keeps its figures and
says why. `--no-llm` makes the plain pitch: figures only, no model call.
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
from glint.llm.gateway import open_gateway
from glint.pitch import service
from glint.pitch.deck import build_deck, side, slide_lines
from glint.pitch.writer import Writing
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
    no_llm: bool = typer.Option(False, "--no-llm", help="The plain pitch: no model calls."),
    pptx: Path | None = typer.Option(None, "--pptx", help="Write the deck to this file."),
) -> None:
    configure_logging()
    if short and long:
        raise _fail("choose --long or --short, not both")
    settings = get_settings()
    paths = Paths.from_settings(settings)
    pointer = read_pointer(paths)
    if pointer is None:
        raise _fail("no build yet: run `glint refresh`")
    build = connect_read_only(build_db_path(pointer, paths))
    index = SearchIndex.from_connection(build)
    found = index.lookup(ticker.strip().upper())
    if found is None:
        raise _fail(f"no company with ticker {ticker!r} in this build")
    user_db = UserDatabase(paths.user_db)
    owner = user_db.ensure().id
    direction = Direction.SHORT if short else Direction.LONG
    prices = PriceBook.from_build(build, pointer.build_id)
    writing: Writing | None = None
    with closing(user_db.connect()) as con:
        report = latest_report(con, owner, found[0].cik)
        if report is None:
            raise _fail(f"no research report for {found[1]} yet: run `glint research {found[1]}`")
        if no_llm:
            made = service.make_pitch(con, owner, report.id, direction, prices=prices)
        else:
            written = service.write_pitch(
                con, owner, report.id, direction, prices=prices,
                gateway=open_gateway(settings, user_db=user_db),
                tickers=lambda t: index.lookup(t) is not None,
            )  # fmt: skip
            made, writing = written.pitch, written.writing
        full, digest = get_report(con, owner, report.id), get_digest(con, owner, report.id)
    assert full is not None and digest is not None
    head = f"[bold]{side(made.direction)} {made.ticker}[/bold]"
    console.print(f"{head} [dim]pitch {made.id} · report {report.id}[/dim]")
    if made.prompt_version is None:
        why = "--no-llm" if writing is None else (writing.empty[0].message or "")
        console.print(f"[yellow]No narrative:[/yellow] figures only. {why}".rstrip())
    else:
        console.print(
            f"[dim]Words by the model (prompt {made.prompt_version}), checked: every figure in"
            " them is one of the report's. They argue a side; they are not facts.[/dim]"
        )
    why_empty = {w.key: w.message for w in writing.empty} if writing is not None else {}
    lines = slide_lines(made, full, digest)
    for s in made.sections:
        console.print(f"\n[bold]{s.title}[/bold]")
        if s.text:
            console.print(s.text, markup=False)
        elif made.prompt_version is not None and s.key in why_empty:
            console.print(f"[yellow]No words:[/yellow] {why_empty[s.key]}")
        for line in lines[s.key] or ["(no figures in the report for this slide)"]:
            console.print(f"  {line}")
    if writing is not None:
        console.print(f"\n[dim]model cost ${writing.cost_usd:.4f}[/dim]")
    if pptx is not None:
        pptx.write_bytes(build_deck(made, full, digest))
        console.print(f"\nDeck written to {pptx}")
