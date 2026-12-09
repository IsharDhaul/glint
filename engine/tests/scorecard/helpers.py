"""Hand-made prices, saved-screen runs and a replayed fund for the scorecard tests.

Invented numbers, never market data. The calendar is every weekday from 2025-10-01 to
2026-02-06: 83 flat sessions of history (the limit checker's ADV needs 63), then ten scenario
sessions `D[0]`..`D[9]` across a month boundary (26–30 Jan, 2–6 Feb 2026). BBB splits 2-for-1
at the open of `D[4]`.
"""

import sqlite3
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from typing import Any

import orjson

from glint.contracts.enums import OrderSide, Sector
from glint.fund.prices import PriceBook, Split
from glint.fund.replay import Scenario, ScenarioOrder, run_scenario
from glint.scorecard.shadow import RankedName, ScreenRun
from tests.fund.helpers import price_book

D = [date(2026, 1, 26) + timedelta(days=i) for i in (0, 1, 2, 3, 4, 7, 8, 9, 10, 11)]
CAPITAL = 100_000.0

SCENARIO_CLOSES: dict[str, list[float]] = {
    "SPY": [400, 402, 404, 400, 396, 400, 408, 412, 410, 416],
    "AAA": [100, 102, 104, 103, 105, 106, 108, 107, 110, 112],
    "BBB": [50, 51, 52, 50, 26, 27, 26.5, 27.5, 28, 28.5],  # 2-for-1 at the open of D[4]
    "CCC": [20, 20.5, 21, 21.5, 22, 22, 22.5, 23, 22, 24],
    "DDD": [40, 41, 42, 44, 43, 45, 46, 44, 47, 48],
}
SECTORS = {
    "AAA": Sector.TECHNOLOGY,
    "BBB": Sector.ENERGY,
    "CCC": Sector.HEALTH_CARE,
    "DDD": Sector.INDUSTRIALS,
}


def calendar() -> list[date]:
    out: list[date] = []
    day = date(2025, 10, 1)
    while day <= D[-1]:
        if day.weekday() < 5:
            out.append(day)
        day += timedelta(days=1)
    return out


def prices(
    extra: dict[str, list[float]] | None = None,
    *,
    splits: dict[str, list[Split]] | None = None,
    sectors: dict[str, Sector] | None = None,
    end: int | None = None,
) -> PriceBook:
    """Flat history at each name's `D[0]` close, then the scenario closes. `extra`: more names
    (up to ten scenario closes each; fewer: the name stops trading), with their own `splits`
    and `sectors`. `end`: a build whose prices stop after scenario session `D[end]`."""
    cal = calendar()
    history = len(cal) - len(D)
    if end is not None:
        cal = cal[: history + end + 1]
    closes = {
        t: ([float(cs[0])] * history + [float(c) for c in cs])[: len(cal)]
        for t, cs in {**SCENARIO_CLOSES, **(extra or {})}.items()
    }
    return price_book(
        cal,
        closes,
        splits={"BBB": [Split(D[4], 1.0, 2.0)], **(splits or {})},
        sectors={**SECTORS, **(sectors or {})},
        build_id="wt63",
    )


def after_close(day: date) -> datetime:
    """22:00 UTC on `day`: after the US close, still that date in UTC."""
    return datetime.combine(day, time(22, 0), tzinfo=UTC)


def run(
    screen: str,
    day: date,
    ranked: list[str] | None,
    *,
    unranked: list[str] | None = None,
    at: datetime | None = None,
) -> ScreenRun:
    """A stored run of `screen` dated `day`: `ranked` names in rank order (None: the run kept no
    ranks), plus `unranked` names that pass without a rank."""
    names = [*(ranked or []), *(unranked or [])]
    ranks = (
        None if ranked is None else tuple(RankedName(t, None, i) for i, t in enumerate(ranked, 1))
    )
    return ScreenRun(
        screen_id=f"s-{screen}",
        screen_name=screen,
        run_id=f"r-{screen}-{day.isoformat()}",
        build_id=f"b-{day.isoformat()}",
        run_at=at or after_close(day),
        tickers=tuple(sorted(names)),
        ranks=ranks,
    )


RUNS = [
    run("Alpha", D[0], ["AAA", "BBB"]),
    run("Beta", D[2], ["CCC", "BBB"]),
    run("Alpha", D[6], ["DDD", "BBB"]),  # AAA has left the screen
]


def store_runs(con: sqlite3.Connection, owner_id: str, runs: list[ScreenRun]) -> None:
    """Insert the runs (and their saved screens) as `ScreenRuns.record` stores them, with the
    dates the test chose."""
    for r in runs:
        con.execute(
            "INSERT OR IGNORE INTO saved_screens (id, owner_id, name, screen_json, created_at,"
            " updated_at) VALUES (?, ?, ?, '{}', '2026-01-01', '2026-01-01')",
            (f"{owner_id}-{r.screen_id}", owner_id, r.screen_name),
        )
        ranked: dict[str, Any] | None = None
        if r.ranks is not None:
            ranked = {
                "v": 1,
                "ranked": True,
                "rows": [
                    {"cik": f"cik-{n.ticker}", "ticker": n.ticker, "rank": n.rank, "score": 1.0}
                    for n in r.ranks
                ],
            }
        con.execute(
            "INSERT INTO screen_runs (id, owner_id, screen_id, build_id, tickers_json, counts_json,"
            " run_at, screen_hash, ranked_json) VALUES (?, ?, ?, ?, ?, '{}', ?, 'h', ?)",
            (
                f"{owner_id}-{r.run_id}",
                owner_id,
                f"{owner_id}-{r.screen_id}",
                r.build_id,
                orjson.dumps(list(r.tickers)).decode(),
                r.run_at.isoformat(),
                None if ranked is None else orjson.dumps(ranked).decode(),
            ),
        )


def fund(
    tmp_path: Path,
    book: PriceBook,
    orders: list[ScenarioOrder] | None = None,
    end: date | None = None,
) -> tuple[sqlite3.Connection, str, Path]:
    """A replayed fund from D[0] in a new user.sqlite: buys 100 AAA after D[0] unless told
    otherwise. Returns (writable connection, owner id, database path)."""
    scenario = Scenario(
        start=D[0],
        capital=CAPITAL,
        end=end,
        orders=orders
        if orders is not None
        else [ScenarioOrder(after=D[0], ticker="AAA", side=OrderSide.BUY, quantity=100)],
    )
    path = tmp_path / "user.sqlite"
    con, replay = run_scenario(book, scenario, path)
    return con, replay.owner_id, path


def plant_debate(
    con: sqlite3.Connection,
    owner_id: str,
    fund_id: str,
    key: str,
    *,
    outcome: str | None = "approve",
    actor: str | None = None,
    conviction: float | None = 0.6,
    p_thesis: float | None = None,
    withheld_turns: int = 0,
    failed_checks: int = 0,
    cost: float = 0.05,
    month: str = "2026-01",
    review: tuple[float, float] | None = None,
    side: OrderSide = OrderSide.BUY,
) -> str:
    """One debate as the agent room stores it: a proposal, an analyst turn (its answer carrying
    `conviction` and, when given, WT-64's `p_thesis`) with a model call costing `cost`, any
    withheld turns and failed limit checks, and a decision (`outcome` None: undecided). `review`:
    a filled order and a 30-day outcome review (name return, SPY return). Returns the decision
    id ('' when undecided)."""
    stamp = f"{month}-15T12:00:00+00:00"
    pid, did = f"{owner_id}-p-{key}", f"{owner_id}-d-{key}"
    con.execute(
        "INSERT INTO proposals (id, owner_id, fund_id, ticker, cik, action, direction, size,"
        " created_at) VALUES (?, ?, ?, 'AAA', '0000000001', 'buy', 'long', 0.05, ?)",
        (pid, owner_id, fund_id, stamp),
    )
    answer: dict[str, Any] = {"action": "buy", "ticker": "AAA"}
    if conviction is not None:
        answer["conviction"] = conviction
    if p_thesis is not None:
        answer["p_thesis"] = p_thesis
    turns = [("analyst", 0, orjson.dumps(answer).decode())] + [("risk", 1, None)] * withheld_turns
    for order, (agent, withheld, output) in enumerate(turns, 1):
        call = f"{pid}-c{order}"
        con.execute(
            "INSERT INTO llm_calls (id, owner_id, purpose, surface, model_role, model, prompt_name,"
            " prompt_version, input_tokens, output_tokens, cost_usd, cache_hit, attempts,"
            " latency_ms, created_at) VALUES (?, ?, 'agent', 'fund', 'reasoning', 'm', 'p', '1',"
            " 1, 1, ?, 0, 1, 1, ?)",
            (call, owner_id, cost if order == 1 else 0.0, stamp),
        )
        con.execute(
            "INSERT INTO agent_turns (id, owner_id, proposal_id, turn_order, agent, model,"
            " prompt_version, inputs_json, output_json, grounded, withheld, llm_call_id, created_at)"
            " VALUES (?, ?, ?, ?, ?, 'm', '1', '{}', ?, ?, ?, ?, ?)",
            (f"{pid}-t{order}", owner_id, pid, order, agent, output, 1 - withheld, withheld, call,
             stamp),
        )  # fmt: skip
    for i in range(failed_checks):
        con.execute(
            "INSERT INTO limit_checks (id, owner_id, proposal_id, stage, mandate_version,"
            " inputs_json, results_json, passed, max_size, created_at)"
            " VALUES (?, ?, ?, 'proposal', 1, '{}', '[]', 0, 0.03, ?)",
            (f"{pid}-k{i}", owner_id, pid, stamp),
        )
    if outcome is None:
        return ""
    con.execute(
        "INSERT INTO decisions (id, owner_id, proposal_id, mode, actor, outcome, size, reason,"
        " exit_triggers_json, created_at) VALUES (?, ?, ?, 'human', ?, ?, 0.05, NULL, '[]', ?)",
        (did, owner_id, pid, actor or owner_id, outcome, stamp),
    )
    if review is not None:
        oid = f"{did}-o"
        con.execute(
            "INSERT INTO orders (id, owner_id, fund_id, decision_id, ticker, side, quantity,"
            " session, created_at) VALUES (?, ?, ?, ?, 'AAA', ?, 1, '2026-01-27', ?)",
            (oid, owner_id, fund_id, did, side.value, stamp),
        )
        con.execute(
            "INSERT INTO fills (id, owner_id, order_id, fund_id, ticker, side, quantity, price,"
            " slippage_bps, commission, session, build_id, created_at)"
            " VALUES (?, ?, ?, ?, 'AAA', ?, 1, 100, 5, 0, '2026-01-27', 'wt63', ?)",
            (f"{oid}-f", owner_id, oid, fund_id, side.value, stamp),
        )
        con.execute(
            "INSERT INTO outcome_reviews (id, owner_id, decision_id, horizon_days, price_return,"
            " spy_price_return, exit_triggers_fired_json, session, created_at)"
            " VALUES (?, ?, ?, 30, ?, ?, '[]', '2026-02-26', ?)",
            (f"{did}-r", owner_id, did, review[0], review[1], stamp),
        )
    return did
