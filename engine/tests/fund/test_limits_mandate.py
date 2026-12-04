"""The mandate: from config, versioned per fund, a change is a new version (WT-22 step 1)."""

# Starlette's TestClient is untyped without the optional httpx2 package.
# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false
import sqlite3
from pathlib import Path

import orjson
import pytest
from fastapi.testclient import TestClient

from glint.api.app import create_app
from glint.contracts.config import load_mandate
from glint.contracts.enums import LimitId, LimitStage
from glint.contracts.fund import LimitResult, MandateLimits
from glint.contracts.room import LimitCheck
from glint.fund import mandate as store
from glint.user.db import UserDatabase, connect, local_owner, migrate, new_id, now_utc


def _add_fund(con: sqlite3.Connection, owner_id: str, name: str = "Paper") -> str:
    fund_id = new_id()
    con.execute(
        "INSERT INTO funds (id, owner_id, name, inception, starting_capital, created_at)"
        " VALUES (?, ?, ?, '2026-12-01', 1000000, ?)",
        (fund_id, owner_id, name, now_utc()),
    )
    return fund_id


@pytest.fixture
def con(tmp_path: Path) -> sqlite3.Connection:
    c = connect(tmp_path / "user.sqlite")
    migrate(c)
    return c


@pytest.fixture
def owner_id(con: sqlite3.Connection) -> str:
    return local_owner(con).id


def test_config_sets_every_limit_and_the_stale_price_limit() -> None:
    limits = store.default_limits()
    assert limits.stale_price_max_sessions == 1
    assert store.problems(limits) == []
    assert limits == load_mandate().mandate


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ({"stale_price_max_sessions": None}, "stale-price limit"),
        ({"allow_shorts": True}, "longs and cash only"),
    ],
)
def test_an_incomplete_or_short_mandate_is_refused(change: dict[str, object], reason: str) -> None:
    limits = store.default_limits().model_copy(update=change)
    with pytest.raises(store.MandateError, match=reason):
        store.validate_limits(limits)


def test_config_with_a_missing_limit_is_refused(tmp_path: Path) -> None:
    text = Path(store.MANDATE_CONFIG).read_text()
    bad = tmp_path / "mandate.yaml"
    bad.write_text(text.replace("stale_price_max_sessions: 1", "stale_price_max_sessions: null"))
    with pytest.raises(store.MandateError, match="stale-price"):
        store.default_limits(bad)


def test_a_fund_starts_at_version_1_and_each_change_is_a_new_version(
    con: sqlite3.Connection, owner_id: str
) -> None:
    fund = _add_fund(con, owner_id)
    v1 = store.initial_version(con, owner_id, fund)
    assert (v1.version, v1.limits) == (1, store.default_limits())
    tighter = v1.limits.model_copy(update={"sector_max": 0.30})
    v2 = store.new_version(con, owner_id, fund, tighter)
    assert v2.version == 2
    assert store.current_mandate(con, owner_id, fund).limits.sector_max == 0.30
    # Earlier versions stay readable: a check can be replayed under the mandate it ran with.
    assert store.mandate_version(con, owner_id, fund, 1).limits.sector_max == 0.35
    assert [m.version for m in store.mandate_history(con, owner_id, fund)] == [1, 2]


def test_versions_are_per_fund(con: sqlite3.Connection, owner_id: str) -> None:
    a, b = _add_fund(con, owner_id, "A"), _add_fund(con, owner_id, "B")
    store.initial_version(con, owner_id, a)
    store.new_version(con, owner_id, a, store.default_limits())
    assert store.initial_version(con, owner_id, b).version == 1


def test_version_1_only_once_and_changes_only_after_it(
    con: sqlite3.Connection, owner_id: str
) -> None:
    fund = _add_fund(con, owner_id)
    with pytest.raises(store.MandateError, match="no mandate yet"):
        store.new_version(con, owner_id, fund, store.default_limits())
    store.initial_version(con, owner_id, fund)
    with pytest.raises(store.MandateError, match="already has a mandate"):
        store.initial_version(con, owner_id, fund)


def test_a_version_can_never_be_edited_in_place(con: sqlite3.Connection, owner_id: str) -> None:
    fund = _add_fund(con, owner_id)
    store.initial_version(con, owner_id, fund)
    with pytest.raises(sqlite3.DatabaseError):
        con.execute("UPDATE mandates SET limits_json = '{}'")
    with pytest.raises(sqlite3.DatabaseError):
        con.execute("DELETE FROM mandates")


def test_another_owners_fund_is_invisible(con: sqlite3.Connection, owner_id: str) -> None:
    fund = _add_fund(con, owner_id)
    store.initial_version(con, owner_id, fund)
    con.execute(
        "INSERT INTO owners (id, name, is_local, settings_json, created_at)"
        " VALUES ('other', 'other', 0, '{}', ?)",
        (now_utc(),),
    )
    with pytest.raises(store.NoFundError):
        store.current_mandate(con, "other", fund)
    with pytest.raises(store.NoFundError):
        store.current_fund_id(con, "other")


def test_a_limit_check_is_recorded_with_its_mandate_version(
    con: sqlite3.Connection, owner_id: str
) -> None:
    fund = _add_fund(con, owner_id)
    store.initial_version(con, owner_id, fund)
    proposal = new_id()
    con.execute(
        "INSERT INTO proposals (id, owner_id, fund_id, ticker, cik, action, direction, size,"
        " created_at) VALUES (?, ?, ?, 'AAA', '0000000001', 'buy', 'long', 0.05, ?)",
        (proposal, owner_id, fund, now_utc()),
    )
    result = LimitResult(
        limit=LimitId.SINGLE_NAME,
        value=0.05,
        threshold=0.15,
        passed=True,
        sentence="AAA would be 5.0%",
    )
    check = LimitCheck(
        stage=LimitStage.PROPOSAL, mandate_version=1, results=[result], passed=True, max_size=0.1
    )
    row_id = store.record_check(con, owner_id, proposal, check, {"book": {"cash": 1.0}})
    row = con.execute("SELECT * FROM limit_checks WHERE id = ?", (row_id,)).fetchone()
    assert (row["stage"], row["mandate_version"], row["passed"], row["max_size"]) == (
        "proposal",
        1,
        1,
        0.1,
    )
    assert store.stored_results(row["results_json"]) == [result]


# --- API ----------------------------------------------------------------------------------------


@pytest.fixture
def api(tmp_path: Path, db_dir: Path) -> tuple[TestClient, UserDatabase]:
    del db_dir  # global settings point at temp dirs
    db = UserDatabase(tmp_path / "api-user.sqlite")
    return TestClient(create_app(user_db=db)), db


def _limits_body(**change: object) -> dict[str, object]:
    return {**store.default_limits().model_dump(mode="json"), **change}


def test_api_before_the_fund_exists_says_so(api: tuple[TestClient, UserDatabase]) -> None:
    client, _ = api
    r = client.get("/api/fund/mandate")
    assert r.status_code == 404
    assert r.json()["error"] == "NOT_FOUND"
    assert "POST /api/fund/init" in r.json()["message"]
    assert client.put("/api/fund/mandate", json=_limits_body()).status_code == 404


def test_api_get_and_put_append_versions(api: tuple[TestClient, UserDatabase]) -> None:
    client, db = api
    owner = db.ensure()
    con = db.connect()
    fund = _add_fund(con, owner.id)
    store.initial_version(con, owner.id, fund)
    con.close()

    r = client.get("/api/fund/mandate")
    assert r.status_code == 200, r.text
    assert (r.json()["mandate"]["version"], r.json()["mandate"]["fund_id"]) == (1, fund)

    r = client.put("/api/fund/mandate", json=_limits_body(single_name_max=0.10))
    assert r.status_code == 200, r.text
    assert r.json()["mandate"]["version"] == 2
    assert client.get("/api/fund/mandate").json()["mandate"]["limits"]["single_name_max"] == 0.10


@pytest.mark.parametrize(
    "change", [{"allow_shorts": True}, {"stale_price_max_sessions": None}, {"cash_floor": 1.5}]
)
def test_api_refuses_a_mandate_that_drops_a_limit(
    api: tuple[TestClient, UserDatabase], change: dict[str, object]
) -> None:
    client, db = api
    owner = db.ensure()
    con = db.connect()
    store.initial_version(con, owner.id, _add_fund(con, owner.id))
    con.close()
    r = client.put("/api/fund/mandate", json=_limits_body(**change))
    assert r.status_code == 422, r.text
    assert client.get("/api/fund/mandate").json()["mandate"]["version"] == 1


def test_limits_model_is_the_contract() -> None:
    # The API body is the contract model itself: no extra knob can ride along.
    with pytest.raises(ValueError):
        MandateLimits.model_validate(_limits_body(override=True))


@pytest.mark.parametrize(
    "change",
    [
        {"order_max_adv_fraction": float("inf")},
        {"order_max_adv_fraction": 1e9},
        {"slippage_bps": float("inf")},
        {"slippage_bps": 10_000},
        {"commission_per_order": float("inf")},
    ],
)
def test_non_finite_or_meaningless_limits_are_refused(change: dict[str, object]) -> None:
    with pytest.raises(store.MandateError):
        store.validate_limits(store.default_limits().model_copy(update=change))


def test_api_refuses_an_infinite_limit_and_the_mandate_stays_readable(
    api: tuple[TestClient, UserDatabase],
) -> None:
    client, db = api
    owner = db.ensure()
    con = db.connect()
    store.initial_version(con, owner.id, _add_fund(con, owner.id))
    con.close()
    raw = orjson.dumps(_limits_body()).decode()
    raw = raw.replace('"order_max_adv_fraction":0.01', '"order_max_adv_fraction":1e999')
    assert "1e999" in raw
    r = client.put("/api/fund/mandate", content=raw, headers={"content-type": "application/json"})
    assert r.status_code == 422, r.text
    got = client.get("/api/fund/mandate")
    assert got.status_code == 200 and got.json()["mandate"]["version"] == 1
