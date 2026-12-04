"""Metering: one `llm_calls` row for every call that reached a model or the cache (PLAN.md §4.4).

A "call" is one `Gateway.complete`. Its row is written when its first request is reserved (cost =
the estimate), raised by each later estimate, and settled to the actual cost after each response,
so spend in flight is visible to every other call. It ends summing every attempt (`attempts` says
how many). A cache hit is a row with `cache_hit = 1` and a cost of $0. A call stopped before
anything was sent (no key, budget, unpriced model) writes no row. The rows are what the budget sums
and what `GET /api/usage` reports.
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


def update_call(con: sqlite3.Connection, row: LlmCallRow) -> None:
    """Rewrite a call's row: its reservation settled, or its final counts."""
    sets = ", ".join(f"{c} = ?" for c in _COLUMNS if c != "id")
    values = tuple(_sql_value(getattr(row, c)) for c in _COLUMNS if c != "id")
    con.execute(f"UPDATE llm_calls SET {sets} WHERE id = ?", (*values, row.id))


def read_calls(con: sqlite3.Connection, owner_id: str) -> list[LlmCallRow]:
    """Every call for an owner, in the order written."""
    sql = f"SELECT {', '.join(_COLUMNS)} FROM llm_calls WHERE owner_id = ?"
    rows = con.execute(f"{sql} ORDER BY created_at, rowid", (owner_id,)).fetchall()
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
