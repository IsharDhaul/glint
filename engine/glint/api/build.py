"""Finding the current build. WT-08 replaces this with a cached read-only connection."""

from pathlib import Path

import duckdb
from pydantic import ValidationError

from glint.contracts.db import CurrentPointer
from glint.core.errors import ContractError
from glint.core.paths import Paths


def read_pointer(paths: Paths | None = None) -> CurrentPointer | None:
    """None if there is no build yet; raises ContractError if current.json is unreadable."""
    p = (paths or Paths.from_settings()).current_pointer
    if not p.exists():
        return None
    try:
        return CurrentPointer.model_validate_json(p.read_text())
    except (ValidationError, ValueError) as exc:
        raise ContractError(f"{p.name} is unreadable: rebuild or fix it") from exc


def current_build_id(paths: Paths | None = None) -> str | None:
    try:
        pointer = read_pointer(paths)
    except ContractError:
        return None
    return pointer.build_id if pointer else None


def build_db_path(pointer: CurrentPointer, paths: Paths | None = None) -> Path:
    return (paths or Paths.from_settings()).db_dir / pointer.path


def connect_read_only(path: Path) -> duckdb.DuckDBPyConnection:
    return duckdb.connect(str(path), read_only=True)
