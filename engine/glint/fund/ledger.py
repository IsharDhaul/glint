"""The fund's ledger (WT-26): every event in order, each carrying the hash of the one before.

`ledger_events` is insert-only (principle 12): a correction is a new event, never an edit. Each
event's `hash` is SHA-256 over the canonical JSON of everything that identifies it:

    {"created_at", "event_type", "fund_id", "payload", "prev_hash", "ref_id", "ref_kind",
     "seq", "session"}

**Canonical JSON** is orjson with sorted keys and no whitespace. Dates are ISO strings, floats
are written in their shortest round-trip form (so reading `payload_json` back and dumping it
again gives the same bytes), and a non-finite float is refused rather than written as null.
The first event of a fund has `prev_hash` null; every later one names its predecessor's hash,
so editing, deleting or reordering any event breaks every hash after it (`verify`).
"""

import hashlib
import math
import sqlite3
from collections.abc import Callable, Generator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any, cast

import orjson

from glint.contracts.enums import LedgerEventType
from glint.contracts.fund import LedgerEvent
from glint.core.errors import GlintError
from glint.user.db import new_id, now_utc

HASH_NAME = "sha256"


class LedgerError(GlintError):
    code = "LEDGER"


@dataclass(frozen=True)
class Recorder:
    """Where row ids and `created_at` stamps come from. `created_at` is always when a row was
    written (wall time), never the fund's session: that is the `session` column. Mocks pass a
    deterministic recorder so regenerated files don't change."""

    now: Callable[[], str] = now_utc
    new_id: Callable[[], str] = new_id


WALL = Recorder()


def deterministic_recorder(start: datetime) -> Recorder:
    """Ids `000…001`, `000…002`, … and a stamp one second apart from `start` (mocks, tests)."""
    counter = iter(range(1, 10**12))
    stamps = iter(range(0, 10**12))

    def _id() -> str:
        return f"{next(counter):032x}"

    def _now() -> str:
        s = next(stamps)
        return datetime.fromtimestamp(start.timestamp() + s, tz=start.tzinfo).isoformat(
            timespec="microseconds"
        )

    return Recorder(now=_now, new_id=_id)


# --- Canonical form ----------------------------------------------------------------------------


def _check_finite(value: object, path: str = "payload") -> None:
    if isinstance(value, float) and not math.isfinite(value):
        raise LedgerError(f"{path} is {value}: the ledger only stores finite numbers")
    if isinstance(value, Mapping):
        items = cast(Mapping[object, object], value)
        for k, v in items.items():
            _check_finite(v, f"{path}.{k}")
    elif isinstance(value, (list, tuple)):
        seq = cast(list[object], value)
        for i, v in enumerate(seq):
            _check_finite(v, f"{path}[{i}]")


def canonical(value: object) -> bytes:
    """Sorted keys, no whitespace, ISO dates, shortest round-trip floats."""
    _check_finite(value)
    return orjson.dumps(value, option=orjson.OPT_SORT_KEYS)


def event_hash(
    *,
    fund_id: str,
    seq: int,
    event_type: str,
    ref_kind: str | None,
    ref_id: str | None,
    session: date | None,
    payload: Mapping[str, Any],
    prev_hash: str | None,
    created_at: str,
) -> str:
    body = {
        "created_at": created_at,
        "event_type": event_type,
        "fund_id": fund_id,
        "payload": payload,
        "prev_hash": prev_hash,
        "ref_id": ref_id,
        "ref_kind": ref_kind,
        "seq": seq,
        "session": session.isoformat() if session else None,
    }
    return hashlib.new(HASH_NAME, canonical(body)).hexdigest()


# --- Writing -----------------------------------------------------------------------------------


@contextmanager
def transaction(con: sqlite3.Connection) -> Generator[None]:
    """BEGIN IMMEDIATE unless the caller already holds a transaction (then it's theirs)."""
    if con.in_transaction:
        yield
        return
    con.execute("BEGIN IMMEDIATE")
    try:
        yield
    except BaseException:
        if con.in_transaction:
            con.execute("ROLLBACK")
        raise
    con.execute("COMMIT")


def append(
    con: sqlite3.Connection,
    owner_id: str,
    fund_id: str,
    event_type: LedgerEventType,
    payload: Mapping[str, Any],
    *,
    session: date | None = None,
    ref_kind: str | None = None,
    ref_id: str | None = None,
    rec: Recorder = WALL,
) -> LedgerEvent:
    """Append one event after the fund's last, inside the caller's transaction if any."""
    body = orjson.loads(canonical(payload))  # what a reader will get back
    with transaction(con):
        last = con.execute(
            "SELECT seq, hash FROM ledger_events WHERE owner_id = ? AND fund_id = ?"
            " ORDER BY seq DESC LIMIT 1",
            (owner_id, fund_id),
        ).fetchone()
        seq = 1 if last is None else int(last["seq"]) + 1
        prev = None if last is None else str(last["hash"])
        created = rec.now()
        digest = event_hash(
            fund_id=fund_id,
            seq=seq,
            event_type=event_type.value,
            ref_kind=ref_kind,
            ref_id=ref_id,
            session=session,
            payload=body,
            prev_hash=prev,
            created_at=created,
        )
        con.execute(
            "INSERT INTO ledger_events (id, owner_id, fund_id, seq, event_type, ref_kind, ref_id,"
            " payload_json, session, prev_hash, hash, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                rec.new_id(),
                owner_id,
                fund_id,
                seq,
                event_type.value,
                ref_kind,
                ref_id,
                canonical(body).decode(),
                session.isoformat() if session else None,
                prev,
                digest,
                created,
            ),
        )
    return LedgerEvent(
        seq=seq,
        event_type=event_type,
        ref_kind=ref_kind,
        ref_id=ref_id,
        session=session,
        payload=body,
        prev_hash=prev,
        hash=digest,
        created_at=datetime.fromisoformat(created),
    )


# --- Reading -----------------------------------------------------------------------------------


@dataclass(frozen=True)
class StoredEvent:
    """An event as stored, with the exact text of its payload (for verification)."""

    event: LedgerEvent
    fund_id: str
    payload_text: str
    created_text: str


def stored(
    con: sqlite3.Connection,
    owner_id: str,
    fund_id: str,
    *,
    types: tuple[LedgerEventType, ...] | None = None,
    tail: int | None = None,
) -> list[StoredEvent]:
    sql = "SELECT * FROM ledger_events WHERE owner_id = ? AND fund_id = ?"
    args: list[object] = [owner_id, fund_id]
    if types:
        sql += f" AND event_type IN ({','.join('?' * len(types))})"
        args += [t.value for t in types]
    if tail is not None:
        sql = f"SELECT * FROM ({sql} ORDER BY seq DESC LIMIT ?) ORDER BY seq"
        args.append(tail)
    else:
        sql += " ORDER BY seq"
    out: list[StoredEvent] = []
    for r in con.execute(sql, args).fetchall():
        out.append(
            StoredEvent(
                event=LedgerEvent(
                    seq=int(r["seq"]),
                    event_type=LedgerEventType(r["event_type"]),
                    ref_kind=r["ref_kind"],
                    ref_id=r["ref_id"],
                    session=date.fromisoformat(r["session"]) if r["session"] else None,
                    payload=orjson.loads(r["payload_json"]),
                    prev_hash=r["prev_hash"],
                    hash=r["hash"],
                    created_at=datetime.fromisoformat(r["created_at"]),
                ),
                fund_id=str(r["fund_id"]),
                payload_text=str(r["payload_json"]),
                created_text=str(r["created_at"]),
            )
        )
    return out


def events(
    con: sqlite3.Connection,
    owner_id: str,
    fund_id: str,
    *,
    types: tuple[LedgerEventType, ...] | None = None,
    tail: int | None = None,
) -> list[LedgerEvent]:
    return [s.event for s in stored(con, owner_id, fund_id, types=types, tail=tail)]


@dataclass(frozen=True)
class ChainCheck:
    ok: bool
    checked: int
    first_bad_seq: int | None = None
    reason: str | None = None


def verify(chain: list[StoredEvent]) -> ChainCheck:
    """Every event's hash recomputes, names its predecessor, and seq runs 1, 2, 3… with no gap.
    `chain` must be the fund's whole ledger in seq order."""
    prev: str | None = None
    for i, s in enumerate(chain, start=1):
        e = s.event
        if e.seq != i:
            return ChainCheck(False, i - 1, e.seq, f"seq {e.seq} where {i} was expected")
        if e.prev_hash != prev:
            return ChainCheck(False, i - 1, e.seq, "prev_hash does not name the event before")
        try:
            same_text = canonical(e.payload).decode() == s.payload_text
        except LedgerError as exc:
            return ChainCheck(False, i - 1, e.seq, str(exc))
        if not same_text:
            return ChainCheck(False, i - 1, e.seq, "payload is not in canonical form")
        digest = event_hash(
            fund_id=s.fund_id,
            seq=e.seq,
            event_type=e.event_type.value,
            ref_kind=e.ref_kind,
            ref_id=e.ref_id,
            session=e.session,
            payload=e.payload,
            prev_hash=e.prev_hash,
            created_at=s.created_text,
        )
        if digest != e.hash:
            return ChainCheck(False, i - 1, e.seq, "hash does not match the event's contents")
        prev = e.hash
    return ChainCheck(True, len(chain))


def verify_fund(con: sqlite3.Connection, owner_id: str, fund_id: str) -> ChainCheck:
    return verify(stored(con, owner_id, fund_id))
