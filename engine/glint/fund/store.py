"""The fund itself: start it, find it, and read its mode (WT-26).

One local fund per owner in v1. `start` creates the `funds` row, mandate version 1 (WT-22) and
the FUND_INIT event in one transaction. The mode is derived from MODE_CHANGE events, never
stored and edited: a fund starts in human mode (D8) and only WT-35's gate can switch it.
"""

import sqlite3
from dataclasses import dataclass
from datetime import date, datetime

from glint.contracts.config import load_mandate
from glint.contracts.enums import FundMode, LedgerEventType
from glint.contracts.fund import Fund, MandateLimits
from glint.core.errors import GlintError
from glint.fund import ledger
from glint.fund import mandate as mandates
from glint.fund.ledger import WALL, Recorder

DEFAULT_NAME = "Glint paper fund"


class FundError(GlintError):
    code = "FUND"


class FundExistsError(FundError):
    code = "FUND_EXISTS"


@dataclass(frozen=True)
class FundRecord:
    id: str
    name: str
    inception: date
    starting_capital: float
    created_at: datetime


def default_capital() -> float:
    return float(load_mandate().starting_capital)


def _record(con: sqlite3.Connection, owner_id: str, row: sqlite3.Row) -> FundRecord:
    """The fund, with its starting capital and inception from the hashed FUND_INIT event, not
    the editable `funds` row (the audit flags a row that disagrees with its event)."""
    init = ledger.events(con, owner_id, row["id"], types=(LedgerEventType.FUND_INIT,))
    if init:
        capital = float(init[0].payload["starting_capital"])
        inception = date.fromisoformat(str(init[0].payload["inception"]))
    else:  # only inside `start`, before its FUND_INIT is appended
        capital = float(row["starting_capital"])
        inception = date.fromisoformat(row["inception"])
    return FundRecord(
        id=row["id"],
        name=row["name"],
        inception=inception,
        starting_capital=capital,
        created_at=datetime.fromisoformat(row["created_at"]),
    )


def current(con: sqlite3.Connection, owner_id: str) -> FundRecord | None:
    row = con.execute(
        "SELECT * FROM funds WHERE owner_id = ? ORDER BY created_at DESC, id DESC LIMIT 1",
        (owner_id,),
    ).fetchone()
    return None if row is None else _record(con, owner_id, row)


def get(con: sqlite3.Connection, owner_id: str, fund_id: str) -> FundRecord:
    row = con.execute(
        "SELECT * FROM funds WHERE owner_id = ? AND id = ?", (owner_id, fund_id)
    ).fetchone()
    if row is None:
        raise FundError(f"No fund {fund_id!r} for this owner")
    return _record(con, owner_id, row)


def row_values(con: sqlite3.Connection, owner_id: str, fund_id: str) -> tuple[float, date]:
    """The `funds` row's own capital and inception (for the audit's comparison)."""
    row = con.execute(
        "SELECT starting_capital, inception FROM funds WHERE owner_id = ? AND id = ?",
        (owner_id, fund_id),
    ).fetchone()
    return float(row[0]), date.fromisoformat(row[1])


def start(
    con: sqlite3.Connection,
    owner_id: str,
    *,
    inception: date,
    capital: float | None = None,
    name: str = DEFAULT_NAME,
    limits: MandateLimits | None = None,
    rec: Recorder = WALL,
) -> FundRecord:
    """Start the owner's fund at `inception` (a session). Refused if one exists (v1: one fund)."""
    cap = default_capital() if capital is None else float(capital)
    if not cap > 0:
        raise FundError("starting capital must be above zero")
    with ledger.transaction(con):
        existing = current(con, owner_id)
        if existing is not None:
            raise FundExistsError(
                f"The fund {existing.name!r} was started on {existing.inception}; v1 runs one fund"
            )
        fund_id = rec.new_id()
        created = rec.now()
        con.execute(
            "INSERT INTO funds (id, owner_id, name, inception, starting_capital, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (fund_id, owner_id, name, inception.isoformat(), cap, created),
        )
        m = mandates.initial_version(con, owner_id, fund_id, limits)
        ledger.append(
            con,
            owner_id,
            fund_id,
            LedgerEventType.FUND_INIT,
            {
                "name": name,
                "starting_capital": cap,
                "inception": inception.isoformat(),
                "mode": FundMode.HUMAN.value,
                "paper_only": True,
            },
            session=inception,
            ref_kind="fund",
            ref_id=fund_id,
            rec=rec,
        )
        ledger.append(
            con,
            owner_id,
            fund_id,
            LedgerEventType.MANDATE_VERSION,
            {"version": m.version, "limits": m.limits.model_dump(mode="json")},
            session=inception,
            ref_kind="mandate",
            ref_id=str(m.version),
            rec=rec,
        )
    return get(con, owner_id, fund_id)


def mode(con: sqlite3.Connection, owner_id: str, fund_id: str) -> FundMode:
    """The last MODE_CHANGE's `to`, else human (D8: autonomy is earned)."""
    evs = ledger.events(con, owner_id, fund_id, types=(LedgerEventType.MODE_CHANGE,), tail=1)
    return FundMode(evs[-1].payload["to"]) if evs else FundMode.HUMAN


def as_contract(con: sqlite3.Connection, owner_id: str, f: FundRecord) -> Fund:
    return Fund(
        id=f.id,
        name=f.name,
        inception=f.inception,
        starting_capital=f.starting_capital,
        mode=mode(con, owner_id, f.id),
        mandate_version=mandates.current_mandate(con, owner_id, f.id).version,
    )
