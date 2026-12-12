"""`glint nebula`: ask Nebula in the terminal, and list the saved chats (WT-71).

    glint nebula ask "What is Adobe's ROIC, and how is it computed?"
    glint nebula ask "And its history?" --chat <id>
    glint nebula chats

`ask` saves the chat in `data/user.sqlite`, as the page does, prints each step as it is stored
and then the checked answer (or why there is none). It can call a model: a reply stops at
`budget.run_usd`. Without `ANTHROPIC_API_KEY` it says so and costs nothing.
"""

import threading
import time
from contextlib import closing
from typing import Annotated

import typer

from glint.api.build import BuildManager, BuildUnavailableError
from glint.contracts.enums import ChatEffort
from glint.contracts.nebula import ConversationItem
from glint.core.errors import GlintError
from glint.core.paths import Paths
from glint.core.settings import get_settings
from glint.llm import format as fmt
from glint.llm.gateway import open_gateway
from glint.nebula import loop, store
from glint.nebula.store import Conversations
from glint.user.db import UserDatabase
from glint.user.repos import NotFoundError

app = typer.Typer(help="Nebula's chat (docs/nebula/CHAT.md): ask in the terminal, list chats.")

POLL_SECONDS = 0.2  # how often `ask` looks for the reply's next stored step. Plumbing.


def open_chat() -> loop.Chat:
    """The chat over the current build and the user database (tests replace it)."""
    settings = get_settings()
    paths = Paths.from_settings(settings)
    build = BuildManager(paths).get()
    user_db = UserDatabase(paths.user_db)
    return loop.Chat(
        user_db=user_db,
        gateway=open_gateway(settings, user_db=user_db),
        build=build,
        paths=paths,
    )


def _labels(chat: loop.Chat) -> dict[str, str]:
    return {m.id: m.label for m in chat.cfg.models}


def render(item: ConversationItem, figures: dict[str, str], models: dict[str, str]) -> list[str]:
    """One stored item as terminal lines. `figures` collects each printed figure by id, so the
    answer's sources can be listed under it."""
    if item.user is not None:
        return [f"You: {item.user.text}"]
    if item.tool_call is not None:
        return [f"  · {item.tool_call.label}…"]
    if item.tool_result is not None:
        r = item.tool_result
        for f in r.figures:
            where = f"; accession {f.accession}" if f.accession else ""
            figures[f.id] = f"{f.label}: {f.text}{where}"
        for e in r.excerpts:
            figures[e.id] = f"“{e.text}” ({e.ticker}, accession {e.accession})"
        return [f"    {r.summary}" if r.ok else f"    nothing: {r.error}"]
    footer = ""
    if item.model is not None:
        cost = fmt.format_price(item.cost_usd or 0.0)
        effort = item.effort.value if item.effort else "?"
        footer = f"{models.get(item.model, item.model)} · {effort} · {cost} · build {item.build_id}"
    if item.plain is not None:
        lines = ["", f"No answer ({item.plain.reason.value}): {item.plain.message}"]
        if item.plain.grounding is not None:
            lines += [f"  - {r}" for r in dict.fromkeys(item.plain.grounding.reasons)]
        return [*lines, footer]
    answer = item.answer
    assert answer is not None
    lines = ["", "Nebula:", answer.text, ""]
    cited = [f"  [{c}] {figures[c]}" for c in answer.cites if c in figures]
    for title, rows in (
        ("Sources", cited),
        ("Nebula’s choices", [f"  - {c}" for c in answer.choices]),
        ("What I don’t know", [f"  - {u}" for u in answer.unknowns]),
        ("Questions this raises", [f"  - {q}" for q in answer.questions]),
        (
            "Next steps",
            [
                f"  - {a.label}: {a.href}" + (" (can call a model there)" if a.costs else "")
                for a in answer.actions
            ],
        ),
    ):
        if rows:
            lines += [f"{title}:", *rows, ""]
    return [*lines, footer]


@app.command()
def ask(
    question: Annotated[str, typer.Argument(help="What to ask Nebula")],
    model: Annotated[
        str | None, typer.Option(help="A model id from chat.models, e.g. claude-sonnet-5-5")
    ] = None,
    effort: Annotated[
        ChatEffort | None, typer.Option(help="low, medium, high, xhigh or max")
    ] = None,
    chat_id: Annotated[
        str | None, typer.Option("--chat", help="Add the question to a saved chat, by its id")
    ] = None,
) -> None:
    """Ask Nebula a question and print its steps and its answer."""
    try:
        chat = open_chat()
        if chat_id is None:
            row, turn_id = loop.start(chat, question, model, effort)
        else:
            row, turn_id = loop.send(chat, chat_id, question, model, effort)
    except BuildUnavailableError as exc:
        typer.echo(f"error: {exc.message}", err=True)
        raise typer.Exit(1) from exc
    except NotFoundError as exc:
        typer.echo(f"error: no chat with id {chat_id}", err=True)
        raise typer.Exit(1) from exc
    except GlintError as exc:
        typer.echo(f"error: {exc.message}", err=True)
        raise typer.Exit(2) from exc
    worker = threading.Thread(target=loop.reply, args=(chat, row.id, turn_id), daemon=True)
    worker.start()
    figures: dict[str, str] = {}
    models = _labels(chat)
    shown = 0
    ended = False
    while not ended:
        alive = worker.is_alive()
        with closing(chat.user_db.connect()) as con:
            rows = Conversations(con, chat.owner_id).items(row.id)
        if shown == 0:
            # Earlier figures of a continued chat, so this answer can cite them.
            for earlier in rows:
                if earlier.turn_id != turn_id:
                    render(store.item(earlier), figures, models)
        mine = [r for r in rows if r.turn_id == turn_id]
        for r in mine[shown:]:
            for line in render(store.item(r), figures, models):
                typer.echo(line)
        shown = len(mine)
        ended = not alive
        if not ended:
            time.sleep(POLL_SECONDS)
    typer.echo(f"chat {row.id}")


@app.command()
def chats() -> None:
    """List the saved chats, newest first."""
    paths = Paths.from_settings()
    user_db = UserDatabase(paths.user_db)
    with closing(user_db.connect()) as con:
        rows = Conversations(con, user_db.ensure().id).all()
    if not rows:
        typer.echo('No chats yet: `glint nebula ask "…"` starts one.')
        return
    for r in rows:
        when = r.updated_at.date().isoformat()
        typer.echo(f"{r.id}  {when}  {r.status.value:7}  {r.title}")
