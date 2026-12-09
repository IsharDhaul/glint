"""What the scorecard reads from `user.sqlite` (WT-63). Every query is a SELECT scoped to one
owner; `read_only` opens the database so that a write would fail (principle 12: nothing here
writes, and the tests prove it with this connection)."""

import sqlite3
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import orjson

from glint.agents.store import LIMIT_CHECKER, ROOM_ERROR
from glint.contracts.enums import OrderSide
from glint.fund import reviews
from glint.scorecard.shadow import RankedName, ScreenRun


def read_only(path: Path) -> sqlite3.Connection:
    """A connection that can't write: SQLite's read-only mode plus `query_only`."""
    con = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA query_only = ON")
    return con


def screen_runs(con: sqlite3.Connection, owner_id: str) -> list[ScreenRun]:
    """Every stored run of the owner's saved screens. A deleted screen's runs were deleted with
    it (WT-12), so a deleted screen never counts."""
    rows = con.execute(
        "SELECT r.id, r.screen_id, s.name, r.build_id, r.run_at, r.tickers_json, r.ranked_json"
        " FROM screen_runs r JOIN saved_screens s ON s.id = r.screen_id AND s.owner_id = r.owner_id"
        " WHERE r.owner_id = ? ORDER BY r.run_at, r.id",
        (owner_id,),
    ).fetchall()
    out: list[ScreenRun] = []
    for r in rows:
        ranks: tuple[RankedName, ...] | None = None
        if r["ranked_json"]:
            stored = orjson.loads(r["ranked_json"])
            if stored.get("ranked"):
                ranks = tuple(
                    RankedName(str(x["ticker"]), x.get("cik"), int(x["rank"]))
                    for x in stored["rows"]
                )
        out.append(
            ScreenRun(
                screen_id=r["screen_id"],
                screen_name=r["name"],
                run_id=r["id"],
                build_id=r["build_id"],
                run_at=datetime.fromisoformat(r["run_at"]),
                tickers=tuple(orjson.loads(r["tickers_json"])),
                ranks=ranks,
            )
        )
    return out


@dataclass(frozen=True)
class DebateRow:
    proposal_id: str
    # approved | resized | rejected | blocked | withheld | no_action | awaiting_decision | running
    status: str
    decided: bool  # a decision by a person or the PM (not the limit checker, not an error)
    cut: bool  # a limit check failed and the debate still traded, smaller (approved, resized)
    turns: int
    withheld_turns: int
    cost_usd: float
    conviction: float | None  # the analyst's last answered conviction
    p_thesis: float | None  # WT-64's probability, once the analyst answers with it
    decision_id: str | None


_OUTCOME = {"approve": "approved", "resize": "resized", "reject": "rejected"}


def debates(con: sqlite3.Connection, owner_id: str, fund_id: str) -> list[DebateRow]:
    """One row per debate (proposal) of this fund, its status derived as the agent room derives
    it (glint.agents.store): blocked, withheld, decided, no action (WT-64: an analyst turn the
    debate marked, by the analyst's own answer or forced by code), awaiting decision or running."""
    out: list[DebateRow] = []
    for p in con.execute(
        "SELECT id FROM proposals WHERE owner_id = ? AND fund_id = ? ORDER BY created_at, id",
        (owner_id, fund_id),
    ).fetchall():
        pid = p["id"]
        turns = con.execute(
            "SELECT t.agent, t.withheld, t.output_json, c.cost_usd,"
            " json_extract(t.inputs_json, '$.no_action') IS NOT NULL AS no_action"
            " FROM agent_turns t"
            " LEFT JOIN llm_calls c ON c.id = t.llm_call_id AND c.owner_id = t.owner_id"
            " WHERE t.owner_id = ? AND t.proposal_id = ? ORDER BY t.turn_order",
            (owner_id, pid),
        ).fetchall()
        d = con.execute(
            "SELECT id, actor, outcome FROM decisions WHERE owner_id = ? AND proposal_id = ?",
            (owner_id, pid),
        ).fetchone()
        failed = con.execute(
            "SELECT count(*) FROM limit_checks"
            " WHERE owner_id = ? AND proposal_id = ? AND passed = 0",
            (owner_id, pid),
        ).fetchone()[0]
        withheld = sum(1 for t in turns if t["withheld"])
        if d is not None and d["actor"] == LIMIT_CHECKER:
            status = "blocked"
        elif d is not None and d["actor"] == ROOM_ERROR:
            status = "withheld"
        elif d is not None:
            status = _OUTCOME.get(str(d["outcome"]), str(d["outcome"]))
        elif withheld:
            status = "withheld"
        elif any(t["no_action"] for t in turns):
            status = "no_action"
        elif any(t["agent"] == "pm" for t in turns):
            status = "awaiting_decision"
        else:
            status = "running"
        conviction: float | None = None
        p_thesis: float | None = None
        for t in turns:
            if t["agent"] == "analyst" and not t["withheld"] and t["output_json"]:
                answer = orjson.loads(t["output_json"])
                conviction = _fraction(answer.get("conviction"))
                p_thesis = _fraction(answer.get("p_thesis"))
        out.append(
            DebateRow(
                proposal_id=pid,
                status=status,
                decided=d is not None and d["actor"] not in (LIMIT_CHECKER, ROOM_ERROR),
                cut=failed > 0 and status in ("approved", "resized"),
                turns=len(turns),
                withheld_turns=withheld,
                cost_usd=sum(float(t["cost_usd"] or 0.0) for t in turns),
                conviction=conviction,
                p_thesis=p_thesis,
                decision_id=None if d is None else d["id"],
            )
        )
    return out


def _fraction(x: object) -> float | None:
    """A stored score in [0, 1]; anything else (absent, not a number, out of range) is not on
    record. The answer schemas bound these fields, so an out-of-range value is a damaged row:
    it is left out of calibration, never clipped into a bucket."""
    if isinstance(x, bool) or not isinstance(x, int | float):
        return None
    return float(x) if 0.0 <= float(x) <= 1.0 else None


@dataclass(frozen=True)
class Matured:
    decision_id: str
    side: OrderSide
    price_return: float
    spy_price_return: float

    @property
    def right(self) -> bool:
        """A buy beat SPY; a sale was followed by the name lagging SPY."""
        lead = self.price_return - self.spy_price_return
        return lead > 0 if self.side is OrderSide.BUY else lead < 0


def matured(
    con: sqlite3.Connection, owner_id: str, fund_id: str, horizon_days: int
) -> list[Matured]:
    """Decisions with an outcome review at the horizon carrying both returns."""
    sides = {s.decision_id: s.side for s in reviews.subjects(con, owner_id, fund_id)}
    out: list[Matured] = []
    for r in con.execute(
        "SELECT decision_id, price_return, spy_price_return FROM outcome_reviews"
        " WHERE owner_id = ? AND horizon_days = ? ORDER BY session, decision_id",
        (owner_id, horizon_days),
    ).fetchall():
        side = sides.get(r["decision_id"])
        if side is None or r["price_return"] is None or r["spy_price_return"] is None:
            continue
        out.append(
            Matured(r["decision_id"], side, float(r["price_return"]), float(r["spy_price_return"]))
        )
    return out


def cost_by_month(
    con: sqlite3.Connection, owner_id: str, fund_id: str
) -> list[tuple[str, float, int]]:
    """(YYYY-MM, dollars, calls) for the model calls behind this fund's debate turns."""
    rows = con.execute(
        "SELECT substr(c.created_at, 1, 7) AS month, sum(c.cost_usd) AS cost, count(*) AS n"
        " FROM agent_turns t JOIN proposals p ON p.id = t.proposal_id AND p.owner_id = t.owner_id"
        " JOIN llm_calls c ON c.id = t.llm_call_id AND c.owner_id = t.owner_id"
        " WHERE t.owner_id = ? AND p.fund_id = ? GROUP BY month ORDER BY month",
        (owner_id, fund_id),
    ).fetchall()
    return [(r["month"], float(r["cost"]), int(r["n"])) for r in rows]
