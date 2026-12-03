"""The user-database contract: row models match the migrations, column for column."""

import sqlite3
from datetime import UTC, date, datetime

import pytest

from glint.contracts.enums import OrderSide
from glint.contracts.fund import Fill, OrderAck, OrderRequest, Position
from glint.contracts.protocols import Broker, Clock, Signal
from glint.contracts.user import INSERT_ONLY_TABLES, OWNERLESS_TABLES, ROW_MODELS
from glint.core.settings import REPO_ROOT

MIGRATIONS = REPO_ROOT / "engine" / "glint" / "user" / "migrations"


@pytest.fixture
def con() -> sqlite3.Connection:
    c = sqlite3.connect(":memory:")
    c.execute(
        "CREATE TABLE schema_migrations (version INTEGER PRIMARY KEY, name TEXT NOT NULL,"
        " applied_at TEXT NOT NULL)"
    )
    for path in sorted(MIGRATIONS.glob("[0-9][0-9][0-9][0-9]_*.sql")):
        c.executescript(path.read_text())
    return c


def _tables(con: sqlite3.Connection) -> list[str]:
    rows = con.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
    )
    return sorted(r[0] for r in rows)


def test_every_table_has_a_row_model(con: sqlite3.Connection) -> None:
    assert _tables(con) == sorted(ROW_MODELS)


@pytest.mark.parametrize("table", sorted(ROW_MODELS))
def test_row_model_fields_match_columns_in_order(con: sqlite3.Connection, table: str) -> None:
    columns = [r[1] for r in con.execute(f"PRAGMA table_info({table})")]
    assert list(ROW_MODELS[table].model_fields) == columns


def test_insert_only_tables_exist(con: sqlite3.Connection) -> None:
    assert set(INSERT_ONLY_TABLES) <= set(_tables(con))
    assert not set(INSERT_ONLY_TABLES) & OWNERLESS_TABLES


class _FakeClock:
    def now(self) -> datetime:
        return datetime(2026, 12, 2, 21, 0, tzinfo=UTC)

    def session(self) -> date:
        return date(2026, 12, 2)


class _FakeBroker:
    name = "fake"

    def submit(self, order: OrderRequest) -> OrderAck:
        return OrderAck(order_id="o1", session=date(2026, 12, 3), accepted=True, reason=None)

    def positions(self, fund_id: str) -> list[Position]:
        return []

    def fills(self, fund_id: str, since: date | None = None) -> list[Fill]:
        return [Fill(order_id="o1", ticker="X", side=OrderSide.BUY, quantity=1, price=1,
                     session=date(2026, 12, 3))]  # fmt: skip


class _FakeSignal:
    name = "fake"
    version = "1"

    def score(self, as_of: date, universe: object) -> dict[str, float | None]:
        return {}


def test_protocols_are_structural() -> None:
    assert isinstance(_FakeClock(), Clock)
    assert isinstance(_FakeBroker(), Broker)
    assert isinstance(_FakeSignal(), Signal)
    assert not isinstance(object(), Broker)
