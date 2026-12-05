"""Shared fixtures for the fund tests: hand-made prices, never real data."""

import sqlite3
from datetime import date
from pathlib import Path
from typing import Any

import orjson
import yaml

from glint.contracts.enums import Sector
from glint.fund.prices import CompanyRef, PriceBook, Series, Split
from glint.user.db import connect, local_owner, migrate

FIXTURES = Path(__file__).parent / "fixtures"
PRICES_YAML = FIXTURES / "prices.yaml"
SCENARIO_YAML = FIXTURES / "scenario.yaml"


def price_book(
    sessions: list[date],
    closes: dict[str, list[float]],
    *,
    splits: dict[str, list[Split]] | None = None,
    sectors: dict[str, Sector] | None = None,
    build_id: str = "test-build",
    volume: float = 1e6,
) -> PriceBook:
    """Closes run from the first session; a shorter list means the name stopped trading."""
    series = {
        t: Series(
            dates=tuple(sessions[: len(cs)]),
            closes=tuple(cs),
            volumes=tuple(volume for _ in cs),
            splits=tuple((splits or {}).get(t, [])),
        )
        for t, cs in closes.items()
    }
    refs = {t: CompanyRef(f"{i:010d}", s) for i, (t, s) in enumerate((sectors or {}).items(), 1)}
    return PriceBook.from_series(build_id, series, refs)


def fixture_prices() -> PriceBook:
    raw: dict[str, Any] = yaml.safe_load(PRICES_YAML.read_text())
    return price_book(
        list(raw["sessions"]),
        {t: [float(c) for c in cs] for t, cs in raw["closes"].items()},
        splits={
            t: [
                Split(x["execution_date"], float(x["split_from"]), float(x["split_to"])) for x in xs
            ]
            for t, xs in raw["splits"].items()
        },
        sectors={t: Sector(s) for t, s in raw["sectors"].items()},
        build_id=raw["build_id"],
    )


def user_db(path: Path) -> tuple[sqlite3.Connection, str]:
    con = connect(path)
    migrate(con)
    return con, local_owner(con).id


def add_decision(
    con: sqlite3.Connection, owner_id: str, fund_id: str, ticker: str, triggers: list[str]
) -> str:
    """A proposal and an approving decision, as WT-33 will write them (tests only)."""
    pid, did = f"p-{ticker}-{len(triggers)}", f"d-{ticker}-{len(triggers)}"
    con.execute(
        "INSERT INTO proposals (id, owner_id, fund_id, ticker, cik, action, direction, size,"
        " created_at) VALUES (?, ?, ?, ?, '0000000001', 'buy', 'long', 0.05, '2026-01-01')",
        (pid, owner_id, fund_id, ticker),
    )
    con.execute(
        "INSERT INTO decisions (id, owner_id, proposal_id, mode, actor, outcome, size, reason,"
        " exit_triggers_json, created_at) VALUES (?, ?, ?, 'human', ?, 'approve', 0.05, NULL, ?,"
        " '2026-01-01')",
        (did, owner_id, pid, owner_id, orjson.dumps(triggers).decode()),
    )
    return did
