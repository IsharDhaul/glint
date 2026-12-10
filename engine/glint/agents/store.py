"""The agent room's rows: proposals, turns, limit checks and decisions (all insert-only).

A debate is a proposal and everything written under it. Nothing is updated: the debate's status
is derived from its rows, in this order:

| Rows | Status |
|---|---|
| a decision by `limit_checker` | blocked (the limit checker allowed no trade) |
| a decision by `room_error` | withheld (the debate stopped on an error, stated in the reason) |
| any other decision | decided |
| a withheld turn | withheld (a turn failed grounding twice; the debate stopped) |
| an analyst turn marked no action | no action (the analyst's own, or forced by code; WT-64). |
| | In a holding review this is a hold (WT-66) |
| a PM turn | awaiting decision |
| otherwise | running |

**The decision fields (WT-64).** `read` gives each turn the analyst's choices as typed fields
(`p_thesis`, `upside`, `downside`, kill criteria, key unknowns), parsed from the answer the turn
stored, and `no_action` from the record the debate wrote beside the turn's inputs. A turn that
gives none (risk, PM, withheld, or stored before WT-64) reads null: nothing is filled in.

**Holding reviews (WT-66).** A debate's kind and, for a review, why it was due are read from its
PROPOSAL ledger event: the event is hashed, so neither can be rewritten, and no column holds
them. A debate whose event names no kind (every one stored before WT-66) is a proposal.
`cited_evidence` on a turn comes from a review's stored answer.

**The order and the build (CONTRACT, after WT-54).** A decided debate's order is the `orders` row
its decision placed (`orders.decision_id`), and its fill session is the one the broker stored by
its rule: nothing is computed here. The build its figures came from is its research report's
(`research_reports.build_id`), not the current build. Both come from rows that existed before the
fields did, so a debate decided before them reads them too.
"""

import sqlite3
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

import orjson
from pydantic import ValidationError

from glint.agents.roles import (
    AnalystAnswer,
    NoActionAnswer,
    ReviewHold,
    ReviewTrade,
    stored_answer,
)
from glint.contracts.enums import (
    AgentRole,
    DebateKind,
    DebateStatus,
    DecisionOutcome,
    Direction,
    FundMode,
    KillCriterionKind,
    LimitStage,
    ProposalAction,
    TradeAction,
)
from glint.contracts.room import (
    AgentTurn,
    Debate,
    DebateOrder,
    DebateSummary,
    Decision,
    KeyUnknown,
    KillCriterion,
    LimitCheck,
    NoAction,
    Proposal,
    ReviewTrigger,
)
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
    action: TradeAction | ProposalAction,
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
    kind: DebateKind = DebateKind.PROPOSAL
    triggers: tuple[ReviewTrigger, ...] = ()  # why a review was due; empty for a proposal
    order: DebateOrder | None = None  # the order the decision placed, if any
    report_build_id: str | None = None  # the build of the report the agents read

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
        if any(t.turn.no_action is not None for t in self.turns):
            return DebateStatus.NO_ACTION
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
            kind=self.kind,
            triggers=list(self.triggers),
            order=self.order,
            report_build_id=self.report_build_id,
        )


def _proposal(row: sqlite3.Row) -> Proposal:
    return Proposal(
        id=row["id"],
        fund_id=row["fund_id"],
        ticker=row["ticker"],
        cik=row["cik"],
        action=ProposalAction(row["action"]),
        direction=Direction(row["direction"]),
        size=float(row["size"]),
        report_id=row["report_id"],
        pitch_id=row["pitch_id"],
        created_at=datetime.fromisoformat(row["created_at"]),
    )


def decision_fields(
    agent: AgentRole, output: dict[str, Any] | None, inputs: dict[str, Any]
) -> dict[str, Any]:
    """A turn's typed decision fields (contracts/room.py `AgentTurn`), from what it stored.

    The analyst's choices come from its answer; `no_action` from the record the debate wrote
    beside the inputs. Anything the turn doesn't give is left out, so the contract's null stands:
    a risk or PM turn, a withheld turn, a turn stored before WT-64. An answer this code can't
    read (an old shape) keeps its raw `output` and gets no typed fields; nothing is guessed."""
    out: dict[str, Any] = {}
    marked = inputs.get("no_action")
    if marked is not None:  # written by the debate, never by a model: a bad one is a bug
        out["no_action"] = NoAction.model_validate(marked)
    if agent is not AgentRole.ANALYST or output is None:
        return out
    try:
        answer = stored_answer(agent, output)
    except ValidationError:
        return out
    if isinstance(answer, ReviewHold | ReviewTrade):
        out["cited_evidence"] = list(answer.cited_evidence)
    if isinstance(answer, NoActionAnswer | ReviewHold):
        out["p_thesis"] = answer.p_thesis
        out["key_unknowns"] = _unknowns(answer.key_unknowns)
    elif isinstance(answer, AnalystAnswer):
        out["p_thesis"], out["upside"], out["downside"] = (
            answer.p_thesis, answer.upside, answer.downside,
        )  # fmt: skip
        if answer.kill_criteria is not None:
            triggers = {t.kind: t.grammar() for t in answer.exit_triggers}
            out["kill_criteria"] = [
                KillCriterion(kind=KillCriterionKind.EXIT_TRIGGER, trigger=triggers[k.exit_trigger])
                if k.exit_trigger is not None
                else KillCriterion(
                    kind=KillCriterionKind.FILING_CONDITION, condition=k.filing_condition
                )
                for k in answer.kill_criteria
            ]
        if answer.key_unknowns is not None:
            out["key_unknowns"] = _unknowns(answer.key_unknowns)
    return out


def _unknowns(items: list[Any]) -> list[KeyUnknown]:
    return [KeyUnknown(question=u.question, resolved_by=u.resolved_by) for u in items]


def opening(
    con: sqlite3.Connection, owner_id: str, proposal_id: str
) -> tuple[DebateKind, tuple[ReviewTrigger, ...]]:
    """A debate's kind and, for a review, why it was due, from its PROPOSAL ledger event."""
    row = con.execute(
        "SELECT payload_json FROM ledger_events WHERE owner_id = ? AND event_type = 'proposal'"
        " AND ref_kind = 'proposal' AND ref_id = ?",
        (owner_id, proposal_id),
    ).fetchone()
    payload: dict[str, Any] = {} if row is None else orjson.loads(row["payload_json"])
    kind = DebateKind(payload.get("kind", DebateKind.PROPOSAL.value))
    triggers = tuple(ReviewTrigger.model_validate(t) for t in payload.get("triggers", []))
    return kind, triggers


def read(con: sqlite3.Connection, owner_id: str, proposal_id: str) -> DebateRecord:
    row = con.execute(
        "SELECT * FROM proposals WHERE owner_id = ? AND id = ?", (owner_id, proposal_id)
    ).fetchone()
    if row is None:
        raise DebateNotFoundError(f"No debate {proposal_id!r}")
    kind, triggers = opening(con, owner_id, proposal_id)
    turns: list[StoredTurn] = []
    for r in con.execute(
        "SELECT * FROM agent_turns WHERE owner_id = ? AND proposal_id = ? ORDER BY turn_order",
        (owner_id, proposal_id),
    ).fetchall():
        agent = AgentRole(r["agent"])
        output = None if r["output_json"] is None else orjson.loads(r["output_json"])
        inputs = orjson.loads(r["inputs_json"])
        turns.append(
            StoredTurn(
                id=r["id"],
                turn=AgentTurn(
                    order=int(r["turn_order"]),
                    agent=agent,
                    model=r["model"],
                    prompt_version=r["prompt_version"],
                    output=output,
                    grounded=bool(r["grounded"]),
                    withheld=bool(r["withheld"]),
                    created_at=datetime.fromisoformat(r["created_at"]),
                    **decision_fields(agent, output, inputs),
                ),
                inputs=inputs,
                llm_call_id=r["llm_call_id"],
            )
        )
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
    proposal = _proposal(row)
    return DebateRecord(
        proposal, turns, checks, decision, kind, triggers,
        order=None if decision is None else placed_order(con, owner_id, decision.id),
        report_build_id=report_build(con, owner_id, proposal.report_id),
    )  # fmt: skip


def placed_order(con: sqlite3.Connection, owner_id: str, decision_id: str) -> DebateOrder | None:
    """The order a decision placed, with the session the broker set for its fill. None when the
    decision placed none (a reject, a block, nothing to trade, or a refusal at submit)."""
    r = con.execute(
        "SELECT id, session FROM orders WHERE owner_id = ? AND decision_id = ?"
        " ORDER BY created_at, rowid LIMIT 1",
        (owner_id, decision_id),
    ).fetchone()
    if r is None:
        return None
    return DebateOrder(id=r["id"], fill_session=date.fromisoformat(r["session"]))


def report_build(con: sqlite3.Connection, owner_id: str, report_id: str | None) -> str | None:
    """The build of the research report a debate read: where its figures came from."""
    if report_id is None:
        return None
    r = con.execute(
        "SELECT build_id FROM research_reports WHERE owner_id = ? AND id = ?",
        (owner_id, report_id),
    ).fetchone()
    return None if r is None else str(r["build_id"])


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
                created_at=rec.proposal.created_at, kind=rec.kind,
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
