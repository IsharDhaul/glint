"""`glint nebula`: ask Nebula in the terminal. A stub until WT-71 builds the chat."""

import typer

app = typer.Typer(help="Nebula's chat (docs/nebula/CHAT.md). Not built yet: WT-71.")

NOT_BUILT = "glint nebula: not built yet (WT-71, docs/worktrees/WT-71-nebula-chat-engine.md)."


@app.command()
def ask(question: str = typer.Argument(..., help="What to ask Nebula")) -> None:
    """Ask Nebula a question and print its steps and its answer."""
    typer.echo(NOT_BUILT, err=True)
    raise typer.Exit(1)


@app.command()
def chats() -> None:
    """List the saved chats."""
    typer.echo(NOT_BUILT, err=True)
    raise typer.Exit(1)
