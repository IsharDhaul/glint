"""Replay (WT-26 step 8): run the fund over past sessions with the replay clock, then audit it.

- `replay_fund`: the owner's fund, from the last session it processed up to the build's latest
  (`glint fund replay`). Idempotent: a processed session is never processed again.
- `run_scenario`: a throwaway fund in its own new `user.sqlite` (never `data/user.sqlite`),
  started on a given session, with scripted orders placed after given closes. The spreadsheet
  check, the tests and the mock fund history use it.

Scenario file (YAML):

    start: 2026-01-02          # the inception session
    capital: 100000            # optional; config default otherwise
    end: 2026-01-09            # optional; the build's last session otherwise
    orders:                    # placed after the close of `after`, fill at the next close
      - {after: 2026-01-02, ticker: AAA, side: buy, quantity: 100}
"""

import sqlite3
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field

from glint.contracts.enums import OrderSide
from glint.contracts.fund import OrderAck, OrderRequest
from glint.core.errors import GlintError
from glint.fund import engine, store
from glint.fund.audit import AuditResult, audit
from glint.fund.broker import PaperBroker
from glint.fund.clock import ReplayClock
from glint.fund.ledger import WALL, Recorder
from glint.fund.prices import PriceBook
from glint.user.db import connect, local_owner, migrate


class ReplayError(GlintError):
    code = "REPLAY"


class ScenarioOrder(BaseModel):
    model_config = ConfigDict(extra="forbid")
    after: date
    ticker: str
    side: OrderSide
    quantity: float = Field(gt=0)


class Scenario(BaseModel):
    model_config = ConfigDict(extra="forbid")
    start: date
    capital: float | None = Field(default=None, gt=0)
    end: date | None = None
    name: str = "Replay scenario"
    orders: list[ScenarioOrder] = Field(default_factory=list[ScenarioOrder])


def load_scenario(path: Path) -> Scenario:
    return Scenario.model_validate(yaml.safe_load(path.read_text()))


@dataclass
class ReplayRun:
    fund_id: str
    owner_id: str
    sessions: list[engine.SessionResult] = field(default_factory=list[engine.SessionResult])
    acks: list[tuple[ScenarioOrder, OrderAck]] = field(
        default_factory=list[tuple[ScenarioOrder, OrderAck]]
    )
    audit: AuditResult | None = None


def replay_fund(
    con: sqlite3.Connection,
    owner_id: str,
    fund_id: str,
    prices: PriceBook,
    through: date | None = None,
    *,
    rec: Recorder = WALL,
) -> ReplayRun:
    run = ReplayRun(fund_id, owner_id)
    run.sessions = engine.advance(con, owner_id, fund_id, prices, through or prices.latest, rec=rec)
    run.audit = audit(con, owner_id, fund_id, prices)
    return run


def run_scenario(
    prices: PriceBook, scenario: Scenario, db_path: Path, rec: Recorder = WALL
) -> tuple[sqlite3.Connection, ReplayRun]:
    """Play `scenario` into a new database at `db_path`. Returns the open connection too, so a
    caller can read the rows it wrote."""
    if db_path.exists():
        raise ReplayError(f"{db_path} exists: a scenario always starts from an empty database")
    end = scenario.end or prices.latest
    if not prices.is_session(scenario.start):
        raise ReplayError(f"start {scenario.start} is not a session in build {prices.build_id}")
    for o in scenario.orders:
        if not prices.is_session(o.after) or not scenario.start <= o.after <= end:
            raise ReplayError(f"order after {o.after}: not a session between start and end")
    db_path.parent.mkdir(parents=True, exist_ok=True)
    con = connect(db_path)
    migrate(con)
    owner_id = local_owner(con).id
    fund = store.start(
        con,
        owner_id,
        inception=scenario.start,
        capital=scenario.capital,
        name=scenario.name,
        rec=rec,
    )
    run = ReplayRun(fund.id, owner_id)
    for session in prices.sessions(None, end):
        if session < scenario.start:
            continue
        run.sessions += engine.advance(con, owner_id, fund.id, prices, session, rec=rec)
        broker = PaperBroker(con, owner_id, prices, ReplayClock(prices.calendar, session), rec)
        for o in scenario.orders:
            if o.after == session:
                ack = broker.submit(
                    OrderRequest(fund_id=fund.id, ticker=o.ticker, side=o.side, quantity=o.quantity)
                )
                run.acks.append((o, ack))
    run.audit = audit(con, owner_id, fund.id, prices)
    return con, run
