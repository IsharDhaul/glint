"""Metering: one `llm_calls` row for every call that reached a model or the cache (PLAN.md §4.4).

A "call" is one `Gateway.complete`. Its row sums every attempt it sent (`attempts` says how many)
and records what it cost; a cache hit is a row with `cache_hit = 1` and a cost of $0. A call
stopped before anything was sent (no key, budget, unpriced model) writes no row: nothing was spent
and nothing was asked. The rows are what the budget sums and what `GET /api/usage` reports.
"""

import sqlite3
from datetime import datetime

from glint.contracts.user import LlmCallRow

_COLUMNS = tuple(LlmCallRow.model_fields)
_INSERT = (
    f"INSERT INTO llm_calls ({', '.join(_COLUMNS)}) VALUES ({', '.join('?' for _ in _COLUMNS)})"
)


def _sql_value(value: object) -> object:
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, datetime):
        return value.isoformat(timespec="microseconds")
    return value


def record_call(con: sqlite3.Connection, row: LlmCallRow) -> None:
    con.execute(_INSERT, tuple(_sql_value(getattr(row, c)) for c in _COLUMNS))


def read_calls(con: sqlite3.Connection, owner_id: str) -> list[LlmCallRow]:
    """Every call for an owner, oldest first (tests and `glint llm usage --calls`)."""
    rows = con.execute(
        f"SELECT {', '.join(_COLUMNS)} FROM llm_calls WHERE owner_id = ? ORDER BY created_at, id",
        (owner_id,),
    ).fetchall()
    return [
        LlmCallRow.model_validate(
            {
                **dict(r),
                "cache_hit": bool(r["cache_hit"]),
                "grounded": None if r["grounded"] is None else bool(r["grounded"]),
            }
        )
        for r in rows
    ]
