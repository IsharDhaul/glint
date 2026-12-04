"""The written mandate (WT-22): taken from config, versioned per fund, never edited in place.

- `config/mandate.yaml` is the default. A fund copies it as version 1 when it starts
  (`initial_version`, called by WT-26's `fund init`).
- A change is a new version (`new_version`): the `mandates` table is insert-only (principle 12),
  so every earlier version stays readable, and every limit check records the version it used.
- `validate_limits` is the gate on every version, from config or from the API. It refuses an
  incomplete mandate (a limit still null) and shorts, which fund v1 doesn't hold (D5).

The limits themselves are enforced by `glint.fund.limits.check`, a pure function. Nothing here
can switch a limit off: a mandate can be changed, but only into another complete mandate that
`check` then enforces (principle 11).
"""

import math
import sqlite3
from datetime import datetime
from pathlib import Path

import orjson

from glint.contracts.config import CONFIG_DIR, load_mandate
from glint.contracts.fund import LimitResult, Mandate, MandateLimits
from glint.contracts.room import LimitCheck
from glint.core.errors import GlintError
from glint.user.db import new_id, now_utc

MANDATE_CONFIG = CONFIG_DIR / "mandate.yaml"


class MandateError(GlintError):
    code = "MANDATE"


class NoFundError(MandateError):
    code = "NO_FUND"


def problems(limits: MandateLimits) -> list[str]:
    """Why these limits can't govern the fund, in plain words. Empty when they can."""
    found: list[str] = []
    for name, value in limits.model_dump().items():
        if isinstance(value, float) and not math.isfinite(value):
            found.append(f"{name} must be a finite number")
    if limits.order_max_adv_fraction > 1:
        found.append("order_max_adv_fraction above 1 (a whole day's volume) is no limit")
    if limits.slippage_bps >= 10_000:
        found.append("slippage_bps must be below 10,000 (100%)")
    if limits.stale_price_max_sessions is None:
        found.append("the stale-price limit (stale_price_max_sessions) is not set")
    if limits.allow_shorts:
        found.append("fund v1 holds longs and cash only (PLAN.md D5): allow_shorts must be false")
    return found


def validate_limits(limits: MandateLimits) -> MandateLimits:
    found = problems(limits)
    if found:
        raise MandateError("mandate refused: " + "; ".join(found))
    return limits


def default_limits(path: Path = MANDATE_CONFIG) -> MandateLimits:
    """The default mandate from config, validated."""
    return validate_limits(load_mandate(path).mandate)


# --- Storage (user.sqlite) ----------------------------------------------------------------------


def _mandate(row: sqlite3.Row) -> Mandate:
    return Mandate(
        fund_id=row["fund_id"],
        version=int(row["version"]),
        limits=MandateLimits.model_validate(orjson.loads(row["limits_json"])),
        created_at=datetime.fromisoformat(row["created_at"]),
    )


def current_fund_id(con: sqlite3.Connection, owner_id: str) -> str:
    """The owner's fund: the most recently started one. One local fund in v1."""
    row = con.execute(
        "SELECT id FROM funds WHERE owner_id = ? ORDER BY created_at DESC, id DESC LIMIT 1",
        (owner_id,),
    ).fetchone()
    if row is None:
        raise NoFundError("No fund yet: start one with POST /api/fund/init")
    return str(row["id"])


def _fund_exists(con: sqlite3.Connection, owner_id: str, fund_id: str) -> None:
    row = con.execute(
        "SELECT 1 FROM funds WHERE id = ? AND owner_id = ?", (fund_id, owner_id)
    ).fetchone()
    if row is None:
        raise NoFundError(f"No fund {fund_id!r} for this owner")


def current_mandate(con: sqlite3.Connection, owner_id: str, fund_id: str) -> Mandate:
    """The fund's latest mandate version."""
    _fund_exists(con, owner_id, fund_id)
    row = con.execute(
        "SELECT * FROM mandates WHERE owner_id = ? AND fund_id = ? ORDER BY version DESC LIMIT 1",
        (owner_id, fund_id),
    ).fetchone()
    if row is None:
        raise MandateError(f"Fund {fund_id!r} has no mandate yet")
    return _mandate(row)


def mandate_version(con: sqlite3.Connection, owner_id: str, fund_id: str, version: int) -> Mandate:
    """One earlier version, for replaying a check against the mandate it ran under."""
    row = con.execute(
        "SELECT * FROM mandates WHERE owner_id = ? AND fund_id = ? AND version = ?",
        (owner_id, fund_id, version),
    ).fetchone()
    if row is None:
        raise MandateError(f"Fund {fund_id!r} has no mandate version {version}")
    return _mandate(row)


def mandate_history(con: sqlite3.Connection, owner_id: str, fund_id: str) -> list[Mandate]:
    rows = con.execute(
        "SELECT * FROM mandates WHERE owner_id = ? AND fund_id = ? ORDER BY version",
        (owner_id, fund_id),
    ).fetchall()
    return [_mandate(r) for r in rows]


def _insert(
    con: sqlite3.Connection, owner_id: str, fund_id: str, limits: MandateLimits, *, first: bool
) -> Mandate:
    validate_limits(limits)
    started = not con.in_transaction
    if started:
        con.execute("BEGIN IMMEDIATE")
    try:
        _fund_exists(con, owner_id, fund_id)
        top = con.execute(
            "SELECT MAX(version) FROM mandates WHERE owner_id = ? AND fund_id = ?",
            (owner_id, fund_id),
        ).fetchone()[0]
        if first and top is not None:
            raise MandateError(f"Fund {fund_id!r} already has a mandate (version {top})")
        if not first and top is None:
            raise MandateError(f"Fund {fund_id!r} has no mandate yet: start the fund first")
        version = 1 if top is None else int(top) + 1
        created = now_utc()
        con.execute(
            "INSERT INTO mandates (id, owner_id, fund_id, version, limits_json, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (
                new_id(),
                owner_id,
                fund_id,
                version,
                orjson.dumps(limits.model_dump(mode="json")).decode(),
                created,
            ),
        )
        if started:
            con.execute("COMMIT")
    except Exception:
        if started and con.in_transaction:
            con.execute("ROLLBACK")
        raise
    return Mandate(
        fund_id=fund_id,
        version=version,
        limits=limits,
        created_at=datetime.fromisoformat(created),
    )


def initial_version(
    con: sqlite3.Connection,
    owner_id: str,
    fund_id: str,
    limits: MandateLimits | None = None,
) -> Mandate:
    """Version 1 for a new fund: the config default unless given. Runs inside the caller's
    transaction when there is one, so `fund init` can create the fund and its mandate together."""
    return _insert(con, owner_id, fund_id, limits or default_limits(), first=True)


def new_version(
    con: sqlite3.Connection, owner_id: str, fund_id: str, limits: MandateLimits
) -> Mandate:
    """A change to the mandate: the next version. Earlier versions are never touched."""
    return _insert(con, owner_id, fund_id, limits, first=False)


def record_check(
    con: sqlite3.Connection,
    owner_id: str,
    proposal_id: str,
    check: LimitCheck,
    inputs: dict[str, object],
) -> str:
    """Append one `limit_checks` row (insert-only). Returns its id. `inputs` is what `check`
    read (see `glint.fund.limits.inputs_record`), so the result can be replayed."""
    row_id = new_id()
    con.execute(
        "INSERT INTO limit_checks (id, owner_id, proposal_id, stage, mandate_version,"
        " inputs_json, results_json, passed, max_size, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            row_id,
            owner_id,
            proposal_id,
            check.stage.value,
            check.mandate_version,
            orjson.dumps(inputs).decode(),
            orjson.dumps([r.model_dump(mode="json") for r in check.results]).decode(),
            int(check.passed),
            check.max_size,
            now_utc(),
        ),
    )
    return row_id


def stored_results(results_json: str) -> list[LimitResult]:
    return [LimitResult.model_validate(r) for r in orjson.loads(results_json)]
