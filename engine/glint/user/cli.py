"""`glint user`: the user database."""

from pathlib import Path

import typer

from glint.core.paths import Paths
from glint.core.settings import get_settings
from glint.user.backup import backup, backups_dir
from glint.user.db import UserDbError

app = typer.Typer(help="User database: backup", no_args_is_help=True)


@app.callback()
def _group() -> None:  # pyright: ignore[reportUnusedFunction]
    """User database: backup."""


@app.command("backup")
def backup_cmd(
    dest: Path | None = typer.Option(
        None, "--dest", help="Folder for the copy (default: ~/GlintData/backups/)."
    ),
) -> None:
    """Dated copy of data/user.sqlite in ~/GlintData/backups/ (SQLite backup API, verified)."""
    settings = get_settings()
    source = Paths.from_settings(settings).user_db
    try:
        result = backup(source, dest.expanduser() if dest else backups_dir(settings))
    except UserDbError as exc:
        typer.echo(f"backup failed: {exc.message}", err=True)
        raise typer.Exit(1) from exc
    typer.echo(f"backed up {source} -> {result.path}")
    typer.echo(
        f"{result.bytes:,} bytes · schema {result.schema_version} · "
        f"integrity_check: {result.integrity}"
    )
