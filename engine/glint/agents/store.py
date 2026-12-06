"""The agent room's rows: proposals, turns, limit checks and decisions (all insert-only).

A debate is a proposal and everything written under it. Nothing is updated: the debate's status
is derived from its rows, in this order:

| Rows | Status |
|---|---|
| a decision by `limit_checker` | blocked (the limit checker allowed no trade) |
| a decision by `room_error` | withheld (the debate stopped on an error, stated in the reason) |
| any other decision | decided |
| a withheld turn | withheld (a turn failed grounding twice; the debate stopped) |
| a PM turn | awaiting decision |
| otherwise | running |
"""

import sqlite3
from dataclasses import dataclass
from datetime import datetime
from typing import Any

import orjson

from glint.contracts.enums import (
    AgentRole,
    DebateStatus,
    DecisionOutcome,
    Direction,
    FundMode,
    LimitStage,
    TradeAction,
)
from glint.contracts.room import AgentTurn, Debate, DebateSummary, Decision, LimitCheck, Proposal
from glint.core.errors import GlintError
from glint.fund import mandate as mandates
from glint.fund.ledger import WALL, Recorder

LIMIT_CHECKER = "limit_checker"
"""The decision actor when the limit checker allows no trade: the debate is blocked."""

ROOM_ERROR = "room_error"
"""The decision actor when a debate stopped on an error: it ends, withheld, with the error."""


class RoomError(GlintError):
    code = "ROOM"


class DecisionTakenError(RoomError):
    """The debate already has its one decision (a second, concurrent approval)."""

    code = "INVALID_DECISION"


class DebateNotFoundError(RoomError):
    code = "NOT_FOUND"


def _dumps(value: object) -> str:
    return orjson.dumps(value).decode()


# --- Writing -----------------------------------------------------------------------------------


def insert_proposal(
    con: sqlite3.Connection,
    owner_id: str,
    *,
    fund_id: str,
    ticker: str,
    cik: str,
    action: TradeAction,
    direction: Direction,
    size: float,
    report_id: str | None,
    rec: Recorder = WALL,
) -> str:
    pid = rec.new_id()
    con.execute(
        "INSERT INTO proposals (id, owner_id, fund_id, ticker, cik, action, direction, size,"
        " report_id, pitch_id, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, ?)",
        (pid, owner_id, fund_id, ticker, cik, action.value, direction.value, size, report_id,
         rec.now()),
    )  # fmt: skip
    return pid


def insert_turn(
    con: sqlite3.Connection,
    owner_id: str,
    *,
    proposal_id: str,
    order: int,
    agent: AgentRole,
    model: str,
    prompt_version: str,
    inputs: dict[str, Any],
    output: dict[str, Any] | None,
    llm_call_id: str | None,
    rec: Recorder = WALL,
) -> str:
    """One turn. `output` None: withheld (not grounded, never shown)."""
    tid = rec.new_id()
    grounded = output is not None
    con.execute(
        "INSERT INTO agent_turns (id, owner_id, proposal_id, turn_order, agent, model,"
        " prompt_version, inputs_json, output_json, grounded, withheld, llm_call_id, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (tid, owner_id, proposal_id, order, agent.value, model, prompt_version, _dumps(inputs),
         None if output is None else _dumps(output), int(grounded), int(not grounded),
         llm_call_id, rec.now()),
    )  # fmt: skip
    return tid


def insert_decision(
    con: sqlite3.Connection,
    owner_id: str,
    *,
    proposal_id: str,
    mode: FundMode,
    actor: str,
    outcome: DecisionOutcome,
    size: float | None,
    reason: str | None,
    exit_triggers: list[str],
    rec: Recorder = WALL,
) -> str:
    taken = con.execute(
        "SELECT 1 FROM decisions WHERE owner_id = ? AND proposal_id = ?", (owner_id, proposal_id)
    ).fetchone()
    if taken is not None:
        raise DecisionTakenError(f"Debate {proposal_id} already has a decision")
    did = rec.new_id()
    con.execute(
        "INSERT INTO decisions (id, owner_id, proposal_id, mode, actor, outcome, size, reason,"
        " exit_triggers_json, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (did, owner_id, proposal_id, mode.value, actor, outcome.value, size, reason,
         _dumps(exit_triggers), rec.now()),
    )  # fmt: skip
    return did


# --- Reading -----------------------------------------------------------------------------------


@dataclass(frozen=True)
class StoredTurn:
    id: str
    turn: AgentTurn
    inputs: dict[str, Any]
    llm_call_id: str | None


@dataclass(frozen=True)
class StoredCheck:
    id: str
    check: LimitCheck
    created_at: datetime


@dataclass(frozen=True)
class StoredDecision:
    id: str
    decision: Decision


@dataclass(frozen=True)
class DebateRecord:
    """Everything stored under one proposal, in order."""

    proposal: Proposal
    turns: list[StoredTurn]
    checks: list[StoredCheck]
    decision: StoredDecision | None

    @property
    def status(self) -> DebateStatus:
        if self.decision is not None:
            if self.decision.decision.actor == LIMIT_CHECKER:
                return DebateStatus.BLOCKED
            if self.decision.decision.actor == ROOM_ERROR:
                return DebateStatus.WITHHELD
            return DebateStatus.DECIDED
        if any(t.turn.withheld for t in self.turns):
            return DebateStatus.WITHHELD
        if any(t.turn.agent is AgentRole.PM for t in self.turns):
            return DebateStatus.AWAITING_DECISION
        return DebateStatus.RUNNING

    def latest(self, agent: AgentRole) -> AgentTurn | None:
        found = [t.turn for t in self.turns if t.turn.agent is agent]
        return found[-1] if found else None

    def debate(self) -> Debate:
        p = self.proposal
        return Debate(
            id=p.id,
            ticker=p.ticker,
            status=self.status,
            created_at=p.created_at,
            proposal=p,
            turns=[t.turn for t in self.turns],
            checks=[c.check for c in self.checks],
            decision=None if self.decision is None else self.decision.decision,
        )


def _proposal(row: sqlite3.Row) -> Proposal:
    return Proposal(
        id=row["id"],
        fund_id=row["fund_id"],
        ticker=row["ticker"],
        cik=row["cik"],
        action=TradeAction(row["action"]),
        direction=Direction(row["direction"]),
        size=float(row["size"]),
        report_id=row["report_id"],
        pitch_id=row["pitch_id"],
        created_at=datetime.fromisoformat(row["created_at"]),
    )


def read(con: sqlite3.Connection, owner_id: str, proposal_id: str) -> DebateRecord:
    row = con.execute(
        "SELECT * FROM proposals WHERE owner_id = ? AND id = ?", (owner_id, proposal_id)
    ).fetchone()
    if row is None:
        raise DebateNotFoundError(f"No debate {proposal_id!r}")
    turns = [
        StoredTurn(
            id=r["id"],
            turn=AgentTurn(
                order=int(r["turn_order"]),
                agent=AgentRole(r["agent"]),
                model=r["model"],
                prompt_version=r["prompt_version"],
                output=None if r["output_json"] is None else orjson.loads(r["output_json"]),
                grounded=bool(r["grounded"]),
                withheld=bool(r["withheld"]),
                created_at=datetime.fromisoformat(r["created_at"]),
            ),
            inputs=orjson.loads(r["inputs_json"]),
            llm_call_id=r["llm_call_id"],
        )
        for r in con.execute(
            "SELECT * FROM agent_turns WHERE owner_id = ? AND proposal_id = ? ORDER BY turn_order",
            (owner_id, proposal_id),
        ).fetchall()
    ]
    checks = [
        StoredCheck(
            id=r["id"],
            check=LimitCheck(
                stage=LimitStage(r["stage"]),
                mandate_version=int(r["mandate_version"]),
                results=mandates.stored_results(r["results_json"]),
                passed=bool(r["passed"]),
                max_size=float(r["max_size"]),
            ),
            created_at=datetime.fromisoformat(r["created_at"]),
        )
        for r in con.execute(
            "SELECT * FROM limit_checks WHERE owner_id = ? AND proposal_id = ?"
            " ORDER BY created_at, rowid",
            (owner_id, proposal_id),
        ).fetchall()
    ]
    d = con.execute(
        "SELECT * FROM decisions WHERE owner_id = ? AND proposal_id = ?"
        " ORDER BY created_at, rowid LIMIT 1",
        (owner_id, proposal_id),
    ).fetchone()
    decision = None
    if d is not None:
        decision = StoredDecision(
            id=d["id"],
            decision=Decision(
                mode=FundMode(d["mode"]),
                actor=d["actor"],
                outcome=DecisionOutcome(d["outcome"]),
                size=None if d["size"] is None else float(d["size"]),
                reason=d["reason"],
                exit_triggers=orjson.loads(d["exit_triggers_json"]),
                created_at=datetime.fromisoformat(d["created_at"]),
            ),
        )
    return DebateRecord(_proposal(row), turns, checks, decision)


def summaries(con: sqlite3.Connection, owner_id: str, limit: int = 200) -> list[DebateSummary]:
    """The owner's debates, newest first."""
    ids = [
        r["id"]
        for r in con.execute(
            "SELECT id FROM proposals WHERE owner_id = ? ORDER BY created_at DESC, rowid DESC"
            " LIMIT ?",
            (owner_id, limit),
        ).fetchall()
    ]
    out: list[DebateSummary] = []
    for pid in ids:
        rec = read(con, owner_id, pid)
        out.append(
            DebateSummary(
                id=pid, ticker=rec.proposal.ticker, status=rec.status,
                created_at=rec.proposal.created_at,
            )
        )  # fmt: skip
    return out


def debate_cost(con: sqlite3.Connection, owner_id: str, proposal_id: str) -> float:
    """What the debate's model calls cost: their `llm_calls` rows (a cache hit is $0)."""
    row = con.execute(
        "SELECT coalesce(sum(c.cost_usd), 0) FROM agent_turns t"
        " JOIN llm_calls c ON c.id = t.llm_call_id AND c.owner_id = t.owner_id"
        " WHERE t.owner_id = ? AND t.proposal_id = ?",
        (owner_id, proposal_id),
    ).fetchone()
    return float(row[0])
