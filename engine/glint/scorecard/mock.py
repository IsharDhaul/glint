"""The scorecard for mock mode (WT-63 step 6): `web/mocks/fund_scorecard.json`, for WT-69.

`glint fixtures synthetic` calls `export_mock` after the fund mock, with the throwaway
`user.sqlite` the illustrative fund was replayed into (`glint.fund.mock`). That fund has
scripted orders and no screens or debates, so this adds, to the throwaway database only:

- one saved screen, "Illustrative screen (synthetic data)", with a stored, ranked run every
  21 sessions over the companies whose bars ship in the mocks (the rank order rotates, so
  names enter and leave);
- eight illustrative debates with every outcome the page must show (approved, resized,
  rejected, blocked, withheld), a conviction each, and a 30-day outcome review where the
  horizon has passed. Each review's returns are computed from the synthetic build's closes,
  never typed in.

Then it writes the API's answer, computed by the same code as the real scorecard. Everything
is synthetic and says so (principle 13): the fund's and the screen's names, on top of the
build's `synthetic: true`. Ids and stamps are fixed, so regenerating changes nothing.
"""

import sqlite3
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path

import duckdb
import orjson

from glint.contracts.fund import ScorecardResponse
from glint.fund import store
from glint.fund.prices import PriceBook
from glint.scorecard import read
from glint.scorecard.build import scorecard

MOCK_FILE = "fund_scorecard.json"
SCREEN_NAME = "Illustrative screen (synthetic data)"
RUN_EVERY_SESSIONS = 21
REVIEW_HORIZON_DAYS = 30

# (outcome, actor: None = the owner, conviction, withheld turns, failed limit checks, cost)
DEBATES: tuple[tuple[str | None, str | None, float, int, int, float], ...] = (
    ("approve", None, 0.82, 0, 0, 0.17),
    ("approve", None, 0.71, 0, 0, 0.16),
    ("resize", None, 0.64, 0, 1, 0.19),
    ("approve", None, 0.55, 0, 0, 0.15),
    ("approve", None, 0.90, 0, 0, 0.18),
    ("reject", None, 0.35, 0, 0, 0.14),
    ("reject", "limit_checker", 0.60, 0, 2, 0.09),
    (None, None, 0.45, 1, 0, 0.11),
)
DEBATE_EVERY_SESSIONS = 9


def _stamp(day: date) -> str:
    """22:00 UTC: after the close, still that session's date."""
    return datetime.combine(day, time(22, 0), tzinfo=UTC).isoformat()


def _plant_runs(
    con: sqlite3.Connection, owner: str, sessions: list[date], tickers: list[str], build_id: str
) -> None:
    con.execute(
        "INSERT INTO saved_screens (id, owner_id, name, screen_json, created_at, updated_at)"
        " VALUES ('mock-screen', ?, ?, '{}', ?, ?)",
        (owner, SCREEN_NAME, _stamp(sessions[0]), _stamp(sessions[0])),
    )
    for k, session in enumerate(sessions[::RUN_EVERY_SESSIONS]):
        shift = (k * 5) % len(tickers)
        order = tickers[shift:] + tickers[:shift]
        n = len(order)
        ranked = {
            "v": 1,
            "ranked": True,
            "rows": [
                {"cik": None, "ticker": t, "rank": i, "score": round(1 - (i - 1) / n, 4)}
                for i, t in enumerate(order, 1)
            ],
        }
        con.execute(
            "INSERT INTO screen_runs (id, owner_id, screen_id, build_id, tickers_json, counts_json,"
            " run_at, screen_hash, ranked_json)"
            " VALUES (?, ?, 'mock-screen', ?, ?, ?, ?, 'mock', ?)",
            (
                f"mock-run-{k}",
                owner,
                f"{build_id}-{k}",  # one run per screen and build (UNIQUE)
                orjson.dumps(sorted(order)).decode(),
                orjson.dumps({"universe": len(order), "total": len(order)}).decode(),
                _stamp(session),
                orjson.dumps(ranked).decode(),
            ),
        )


def _plant_debates(
    con: sqlite3.Connection,
    owner: str,
    fund_id: str,
    *,
    sessions: list[date],
    tickers: list[str],
    prices: PriceBook,
) -> None:
    for i, (outcome, actor, conviction, withheld, failed, cost) in enumerate(DEBATES):
        session = sessions[i * DEBATE_EVERY_SESSIONS]
        ticker = tickers[i % len(tickers)]
        stamp, pid, did = _stamp(session), f"mock-p{i}", f"mock-d{i}"
        con.execute(
            "INSERT INTO proposals (id, owner_id, fund_id, ticker, cik, action, direction, size,"
            " created_at) VALUES (?, ?, ?, ?, '', 'buy', 'long', 0.05, ?)",
            (pid, owner, fund_id, ticker, stamp),
        )
        answer = orjson.dumps({"action": "buy", "ticker": ticker, "conviction": conviction})
        turns = [("analyst", 0, answer.decode()), *[("risk", 1, None)] * withheld]
        for order, (agent, held_back, output) in enumerate(turns, 1):
            con.execute(
                "INSERT INTO llm_calls (id, owner_id, purpose, surface, model_role, model,"
                " prompt_name, prompt_version, input_tokens, output_tokens, cost_usd, cache_hit,"
                " attempts, latency_ms, created_at) VALUES (?, ?, 'agent', 'fund', 'reasoning',"
                " 'illustrative', 'mock', '1', 0, 0, ?, 0, 1, 0, ?)",
                (f"{pid}-c{order}", owner, cost if order == 1 else 0.0, stamp),
            )
            con.execute(
                "INSERT INTO agent_turns (id, owner_id, proposal_id, turn_order, agent, model,"
                " prompt_version, inputs_json, output_json, grounded, withheld, llm_call_id,"
                " created_at) VALUES (?, ?, ?, ?, ?, 'illustrative', '1', '{}', ?, ?, ?, ?, ?)",
                (f"{pid}-t{order}", owner, pid, order, agent, output, 1 - held_back, held_back,
                 f"{pid}-c{order}", stamp),
            )  # fmt: skip
        for k in range(failed):
            con.execute(
                "INSERT INTO limit_checks (id, owner_id, proposal_id, stage, mandate_version,"
                " inputs_json, results_json, passed, max_size, created_at)"
                " VALUES (?, ?, ?, 'proposal', 1, '{}', '[]', 0, 0.03, ?)",
                (f"{pid}-k{k}", owner, pid, stamp),
            )
        if outcome is None:
            continue
        con.execute(
            "INSERT INTO decisions (id, owner_id, proposal_id, mode, actor, outcome, size, reason,"
            " exit_triggers_json, created_at) VALUES (?, ?, ?, 'human', ?, ?, ?, NULL, '[]', ?)",
            (
                did,
                owner,
                pid,
                actor or owner,
                outcome,
                None if outcome == "reject" else 0.05,
                stamp,
            ),
        )
        if outcome == "reject":
            continue
        # A filled order, so the decision has a side and a fill to review from: the next
        # session's close, as the broker fills. Not on the ledger: the mock fund's book, NAV
        # and turnover stay the scripted scenario's.
        fill_session = prices.next_session(session)
        fill_close = prices.close(ticker, fill_session)
        due = prices.first_session_on_or_after(fill_session + timedelta(days=REVIEW_HORIZON_DAYS))
        if fill_close is None:
            continue
        con.execute(
            "INSERT INTO orders (id, owner_id, fund_id, decision_id, ticker, side, quantity,"
            " session, created_at) VALUES (?, ?, ?, ?, ?, 'buy', 1, ?, ?)",
            (f"{did}-o", owner, fund_id, did, ticker, fill_session.isoformat(), stamp),
        )
        con.execute(
            "INSERT INTO fills (id, owner_id, order_id, fund_id, ticker, side, quantity, price,"
            " slippage_bps, commission, session, build_id, created_at)"
            " VALUES (?, ?, ?, ?, ?, 'buy', 1, ?, 0, 0, ?, ?, ?)",
            (f"{did}-f", owner, f"{did}-o", fund_id, ticker, fill_close, fill_session.isoformat(),
             prices.build_id, stamp),
        )  # fmt: skip
        if due is None or due > sessions[-1]:
            continue  # the horizon hasn't passed: decided, not matured
        mark, spy_then = prices.mark(ticker, due), prices.close(prices.benchmark, fill_session)
        spy_now = prices.close(prices.benchmark, due)
        if mark is None or spy_then is None or spy_now is None:
            continue
        ratio = prices.split_ratio(ticker, fill_session, due)
        con.execute(
            "INSERT INTO outcome_reviews (id, owner_id, decision_id, horizon_days, price_return,"
            " spy_price_return, exit_triggers_fired_json, session, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, '[]', ?, ?)",
            (f"{did}-r", owner, did, REVIEW_HORIZON_DAYS, mark.close * ratio / fill_close - 1,
             spy_now / spy_then - 1, due.isoformat(), _stamp(due)),
        )  # fmt: skip


def response(build_db: Path, user_db: Path, tickers: list[str]) -> ScorecardResponse:
    """Plant the illustrative screen runs and debates in `user_db` (the fund mock's throwaway
    database, never data/user.sqlite), then compute its scorecard through a read-only
    connection."""
    build = duckdb.connect(str(build_db), read_only=True)
    row = build.execute("SELECT value FROM build_meta WHERE key = 'build_id'").fetchone()
    prices = PriceBook.from_build(build, str(row[0]) if row else "synthetic")
    con = sqlite3.connect(user_db)
    con.row_factory = sqlite3.Row
    owner = con.execute("SELECT id FROM owners WHERE is_local = 1").fetchone()[0]
    fund = store.current(con, owner)
    assert fund is not None
    sessions = [d for d in prices.sessions(None, prices.latest) if d >= fund.inception]
    names = [t for t in tickers if prices.close(t, sessions[0]) is not None]
    with con:
        _plant_runs(con, owner, sessions, names, prices.build_id)
        _plant_debates(con, owner, fund.id, sessions=sessions, tickers=names, prices=prices)
    con.close()
    ro = read.read_only(user_db)
    try:
        card = scorecard(ro, owner, fund, prices)
    finally:
        ro.close()
        build.close()
    return ScorecardResponse(build_id=prices.build_id, scorecard=card)


def export_mock(build_db: Path, user_db: Path, tickers: list[str], out: Path) -> Path:
    body = response(build_db, user_db, tickers).model_dump(mode="json")
    out.mkdir(parents=True, exist_ok=True)
    path = out / MOCK_FILE
    path.write_bytes(orjson.dumps(body, option=orjson.OPT_INDENT_2 | orjson.OPT_SORT_KEYS) + b"\n")
    return path
