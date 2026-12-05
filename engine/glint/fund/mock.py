"""A synthetic fund history for mock mode (WT-26): `web/mocks/fund*.json`.

`glint fixtures synthetic` calls `export_mocks` after writing the synthetic build. It replays a
fixed, illustrative scenario on that build's bars (the companies whose bars ship in
`web/mocks/prices.json`), in a throwaway `user.sqlite`, through the same code the real fund uses,
and writes the API's answers for that fund. Ids and timestamps come from a deterministic
recorder, so regenerating the mocks changes nothing. The fund's name says it's illustrative
(principle 13), on top of the build's `synthetic: true`.
"""

import math
import sqlite3
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import duckdb
import orjson

from glint.contracts.enums import OrderSide
from glint.contracts.fund import FundResponse, LedgerResponse, NavResponse, PositionsResponse
from glint.fund import ledger, store, views
from glint.fund.ledger import deterministic_recorder
from glint.fund.prices import PriceBook
from glint.fund.replay import Scenario, ScenarioOrder, run_scenario

MOCK_FUND_NAME = "Illustrative paper fund (synthetic data)"
MOCK_CAPITAL = 1_000_000.0
MOCK_SESSIONS = 120  # about six months of history before the build's last session
MOCK_STAMP = datetime(2026, 1, 2, tzinfo=UTC)
MOCK_FILES = ("fund.json", "fund_positions.json", "fund_nav.json", "fund_ledger.json")


def scenario(prices: PriceBook, tickers: list[str]) -> Scenario:
    """Six names bought at inception at about 12% each, one trimmed after two months, one sold
    after four. Sizes are whole shares from the inception close."""
    cal = prices.sessions(None, prices.latest)[-MOCK_SESSIONS:]
    start = cal[0]
    names = [t for t in tickers if prices.close(t, start)][:6]
    orders: list[ScenarioOrder] = []
    for t in names:
        close = prices.close(t, start)
        assert close is not None
        orders.append(
            ScenarioOrder(
                after=start, ticker=t, side=OrderSide.BUY,
                quantity=max(1.0, float(math.floor(0.12 * MOCK_CAPITAL / close))),
            )
        )  # fmt: skip
    if len(orders) >= 2:
        orders.append(
            ScenarioOrder(
                after=cal[40], ticker=orders[0].ticker, side=OrderSide.SELL,
                quantity=float(math.floor(orders[0].quantity / 3)),
            )
        )  # fmt: skip
        orders.append(
            ScenarioOrder(
                after=cal[80], ticker=orders[1].ticker, side=OrderSide.SELL,
                quantity=orders[1].quantity,
            )
        )  # fmt: skip
    return Scenario(start=start, capital=MOCK_CAPITAL, name=MOCK_FUND_NAME, orders=orders)


def build_history(build_db: Path, tickers: list[str], user_db: Path) -> sqlite3.Connection:
    con = duckdb.connect(str(build_db), read_only=True)
    row = con.execute("SELECT value FROM build_meta WHERE key = 'build_id'").fetchone()
    prices = PriceBook.from_build(con, str(row[0]) if row else "synthetic")
    rec = deterministic_recorder(MOCK_STAMP)
    ucon, _ = run_scenario(prices, scenario(prices, tickers), user_db, rec)
    return ucon


def responses(ucon: sqlite3.Connection, prices: PriceBook) -> dict[str, dict[str, Any]]:
    owner = ucon.execute("SELECT id FROM owners WHERE is_local = 1").fetchone()[0]
    f = store.current(ucon, owner)
    assert f is not None
    session, positions, cash = views.positions(ucon, owner, f, prices)
    bodies = {
        "fund.json": FundResponse(
            build_id=prices.build_id,
            fund=store.as_contract(ucon, owner, f),
            summary=views.summary(ucon, owner, f),
        ),
        "fund_positions.json": PositionsResponse(
            build_id=prices.build_id, session=session, positions=positions, cash=cash
        ),
        "fund_nav.json": NavResponse(
            build_id=prices.build_id, points=views.nav_points(ucon, owner, f.id)
        ),
        "fund_ledger.json": LedgerResponse(
            build_id=prices.build_id,
            events=ledger.events(ucon, owner, f.id),
            chain_verified=ledger.verify_fund(ucon, owner, f.id).ok,
        ),
    }
    return {k: v.model_dump(mode="json") for k, v in bodies.items()}


def export_mocks(
    build_db: Path, tickers: list[str], out: Path, *, work: Path | None = None
) -> Path:
    """Write the four mock files; returns the throwaway user.sqlite they came from (in `work`,
    else a new temporary folder)."""
    folder = work or Path(tempfile.mkdtemp(prefix="glint-fund-mock-"))
    user_db = folder / "user.sqlite"
    ucon = build_history(build_db, tickers, user_db)
    con = duckdb.connect(str(build_db), read_only=True)
    row = con.execute("SELECT value FROM build_meta WHERE key = 'build_id'").fetchone()
    prices = PriceBook.from_build(con, str(row[0]) if row else "synthetic")
    out.mkdir(parents=True, exist_ok=True)
    for name, body in responses(ucon, prices).items():
        (out / name).write_bytes(
            orjson.dumps(body, option=orjson.OPT_INDENT_2 | orjson.OPT_SORT_KEYS) + b"\n"
        )
    ucon.close()
    return user_db
