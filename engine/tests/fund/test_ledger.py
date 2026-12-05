"""The ledger: append-only, hash-chained, canonical payloads (WT-26 step 3)."""

import hashlib
import sqlite3
from datetime import UTC, date, datetime
from pathlib import Path

import orjson
import pytest

from glint.contracts.enums import LedgerEventType as T
from glint.fund import ledger
from glint.user.db import connect, local_owner, migrate


@pytest.fixture
def con(tmp_path: Path) -> sqlite3.Connection:
    c = connect(tmp_path / "user.sqlite")
    migrate(c)
    return c


@pytest.fixture
def owner(con: sqlite3.Connection) -> str:
    owner_id = local_owner(con).id
    for fid in ("f1", "f2"):
        con.execute(
            "INSERT INTO funds (id, owner_id, name, inception, starting_capital, created_at)"
            " VALUES (?, ?, 'x', '2026-01-02', 1000, '2026-01-02T00:00:00+00:00')",
            (fid, owner_id),
        )
    return owner_id


def test_first_event_has_no_prev_and_each_names_the_last(
    con: sqlite3.Connection, owner: str
) -> None:
    a = ledger.append(con, owner, "f1", T.FUND_INIT, {"capital": 1000.0})
    b = ledger.append(con, owner, "f1", T.NAV, {"nav": 1000.0}, session=date(2026, 1, 2))
    other = ledger.append(con, owner, "f2", T.FUND_INIT, {"capital": 5.0})
    assert (a.seq, a.prev_hash) == (1, None)
    assert (b.seq, b.prev_hash) == (2, a.hash)
    assert (other.seq, other.prev_hash) == (1, None)  # chains are per fund
    assert ledger.verify_fund(con, owner, "f1").ok
    assert ledger.verify_fund(con, owner, "f2").ok


def test_hash_is_sha256_of_the_documented_canonical_body(
    con: sqlite3.Connection, owner: str
) -> None:
    e = ledger.append(
        con, owner, "f1", T.NAV, {"nav": 0.1, "b": [1, 2.5]}, session=date(2026, 1, 2)
    )
    created = con.execute("SELECT created_at FROM ledger_events").fetchone()[0]
    body = (
        f'{{"created_at":"{created}","event_type":"nav","fund_id":"f1",'
        '"payload":{"b":[1,2.5],"nav":0.1},'
        '"prev_hash":null,"ref_id":null,"ref_kind":null,"seq":1,"session":"2026-01-02"}'
    )
    assert e.hash == hashlib.sha256(body.encode()).hexdigest()


def test_payload_round_trips_to_the_same_bytes(con: sqlite3.Connection, owner: str) -> None:
    payload = {"z": 1 / 3, "a": 1e-17, "n": None, "d": date(2026, 1, 2), "big": 123456789.123}
    ledger.append(con, owner, "f1", T.FILL, payload)
    text = con.execute("SELECT payload_json FROM ledger_events").fetchone()[0]
    assert ledger.canonical(orjson.loads(text)).decode() == text
    assert orjson.loads(text)["d"] == "2026-01-02"


def test_non_finite_numbers_are_refused(con: sqlite3.Connection, owner: str) -> None:
    for bad in (float("nan"), float("inf")):
        with pytest.raises(ledger.LedgerError):
            ledger.append(con, owner, "f1", T.NAV, {"x": {"y": [bad]}})
    assert con.execute("SELECT count(*) FROM ledger_events").fetchone()[0] == 0


def test_rows_are_insert_only(con: sqlite3.Connection, owner: str) -> None:
    ledger.append(con, owner, "f1", T.FUND_INIT, {})
    with pytest.raises(sqlite3.DatabaseError):
        con.execute("UPDATE ledger_events SET payload_json = '{}'")
    with pytest.raises(sqlite3.DatabaseError):
        con.execute("DELETE FROM ledger_events")


def _tamper(con: sqlite3.Connection, sql: str) -> None:
    """Edit behind the triggers' back, as an attacker with the file would."""
    con.execute("DROP TRIGGER ledger_events_no_update")
    con.execute("DROP TRIGGER ledger_events_no_delete")
    con.execute(sql)


@pytest.mark.parametrize(
    ("sql", "bad_seq"),
    [
        ("UPDATE ledger_events SET payload_json = '{\"nav\":2.0}' WHERE seq = 2", 2),
        ("UPDATE ledger_events SET payload_json = '{ \"nav\":1.0}' WHERE seq = 2", 2),
        ("UPDATE ledger_events SET session = '2026-01-05' WHERE seq = 2", 2),
        ("UPDATE ledger_events SET created_at = '2027-01-01T00:00:00+00:00' WHERE seq = 1", 1),
        ("DELETE FROM ledger_events WHERE seq = 2", 3),
        ("UPDATE ledger_events SET event_type = 'fill' WHERE seq = 3", 3),
    ],
)
def test_any_edit_breaks_the_chain(
    con: sqlite3.Connection, owner: str, sql: str, bad_seq: int
) -> None:
    ledger.append(con, owner, "f1", T.FUND_INIT, {"capital": 1000.0})
    ledger.append(con, owner, "f1", T.NAV, {"nav": 1.0}, session=date(2026, 1, 2))
    ledger.append(con, owner, "f1", T.NAV, {"nav": 1.5}, session=date(2026, 1, 5))
    assert ledger.verify_fund(con, owner, "f1").ok
    _tamper(con, sql)
    check = ledger.verify_fund(con, owner, "f1")
    assert not check.ok
    assert check.first_bad_seq == bad_seq


def test_tail_and_types(con: sqlite3.Connection, owner: str) -> None:
    for i in range(5):
        ledger.append(con, owner, "f1", T.NAV if i % 2 else T.FILL, {"i": i})
    assert [e.seq for e in ledger.events(con, owner, "f1", tail=2)] == [4, 5]
    assert [e.payload["i"] for e in ledger.events(con, owner, "f1", types=(T.NAV,))] == [1, 3]


def test_append_rolls_back_with_the_callers_transaction(
    con: sqlite3.Connection, owner: str
) -> None:
    con.execute("BEGIN IMMEDIATE")
    ledger.append(con, owner, "f1", T.FUND_INIT, {})
    con.execute("ROLLBACK")
    assert con.execute("SELECT count(*) FROM ledger_events").fetchone()[0] == 0


def test_deterministic_recorder() -> None:
    rec = ledger.deterministic_recorder(datetime(2026, 1, 2, tzinfo=UTC))
    assert [rec.new_id(), rec.new_id()] == [f"{1:032x}", f"{2:032x}"]
    assert rec.now() == "2026-01-02T00:00:00.000000+00:00"
    assert rec.now() == "2026-01-02T00:00:01.000000+00:00"
