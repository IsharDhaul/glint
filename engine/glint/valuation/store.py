"""Stored valuations (WT-25): one `valuations` row per DCF a person or an agent asks for.

The row keeps the assumptions, who set them (`set_by`, principle 10), the result and the build it
ran on, so a research report or an agent turn can cite exactly what was computed.
"""

import sqlite3

from glint.contracts.enums import ValuationKind
from glint.contracts.valuation import DcfResponse
from glint.user.db import new_id, now_utc
from glint.user.repos import write


def record_dcf(con: sqlite3.Connection, owner_id: str, cik: str, response: DcfResponse) -> str:
    """Insert one row and return its id. `build_id` must be known: a valuation without a build
    can't be traced back to its inputs."""
    if response.build_id is None:
        raise ValueError("a stored valuation needs the build it ran on")
    row_id = new_id()
    with write(con):
        con.execute(
            "INSERT INTO valuations (id, owner_id, ticker, cik, build_id, kind, assumptions_json,"
            " result_json, set_by, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [
                row_id,
                owner_id,
                response.ticker,
                cik,
                response.build_id,
                ValuationKind.DCF.value,
                response.assumptions.model_dump_json(),
                response.model_dump_json(include={"result", "inputs"}),
                response.set_by.value,
                now_utc(),
            ],
        )
    return row_id
