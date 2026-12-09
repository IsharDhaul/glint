"""What the agents read, built in code (WT-33 step 3). No model computes any of it.

- **The digest** (WT-29), as the research narrative's model view, plus `claims`: every figure
  with a value under its key, so the analyst can cite what its thesis rests on. This is the
  cached `context` of every turn of a debate.
- **The book**: NAV, cash, drawdown and each holding's weight, from the fills-derived book
  (WT-26) marked at the session's closes.
- **Limit results**: what the mandate allows now (the largest size every limit passes) and,
  after a proposal, the limit checker's sentences on it.
- **Correlation** of the name's daily returns with each holding's, over the last
  `correlation_sessions` sessions (config/agents.yaml). Returns are split-adjusted
  (close × the split ratio since the previous session ÷ the previous close − 1). Both names need
  a close on every session of the window; otherwise the value is "—" with the reason.
- **History**: earlier decisions on the same company and their outcome reviews, and earlier
  debates on it that ended with no action (the reason code and who chose it; never the prose,
  NEBULA.md N5).

Every figure is formatted with `glint.llm.format`, as the page shows it, so a model that quotes
a figure writes exactly what the source holds (and grounding can check it). Agents never see a
stress score (D9): nothing here reads `calls/`.
"""

import itertools
import math
import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any

import orjson

from glint.contracts.enums import Direction, LedgerEventType, LimitStage, OrderSide
from glint.contracts.fund import Mandate
from glint.contracts.room import LimitCheck
from glint.fund import book as books
from glint.fund import ledger, limits
from glint.fund import mandate as mandates
from glint.fund.broker import pending_orders
from glint.fund.prices import PriceBook
from glint.fund.store import FundRecord
from glint.llm import format as fmt
from glint.research.digest import Digest
from glint.research.narrative import model_view

MISSING = "—"


# --- The digest --------------------------------------------------------------------------------


def claims_view(d: Digest) -> dict[str, str]:
    """Every figure with a value (a claim), by key: "label: display"."""
    return {f.key: f"{f.label}: {f.display}" for f in d.figures() if f.value is not None}


def digest_context(d: Digest) -> dict[str, Any]:
    """The cached context every turn of a debate re-reads."""
    return {"digest": model_view(d), "claims": claims_view(d)}


# --- The fund ----------------------------------------------------------------------------------


@dataclass(frozen=True)
class FundState:
    """The fund at one session, in the limit checker's terms, and how a model reads it."""

    fund: FundRecord
    mandate: Mandate
    session: date
    book: limits.Book
    prices: limits.Prices
    nav: float

    def weight(self, ticker: str) -> float:
        held = sum(h.quantity * h.close for h in self.book.holdings if h.ticker == ticker)
        return held / self.nav if self.nav > 0 else 0.0


def peak_nav(con: sqlite3.Connection, owner_id: str, fund_id: str) -> float | None:
    row = con.execute(
        "SELECT max(nav) FROM nav_snapshots WHERE owner_id = ? AND fund_id = ?",
        (owner_id, fund_id),
    ).fetchone()
    return None if row is None or row[0] is None else float(row[0])


def quote(prices: PriceBook, ticker: str, session: date) -> limits.Quote:
    mark = prices.mark(ticker, session)
    if mark is None:
        return limits.Quote(close=None, close_date=None, adv=None)
    return limits.Quote(mark.close, mark.close_date, prices.adv(ticker, session))


def fund_state(
    con: sqlite3.Connection,
    owner_id: str,
    fund: FundRecord,
    prices: PriceBook,
    *,
    session: date,
    ticker: str,
) -> FundState:
    """The book before a trade in `ticker`, at `session`'s closes, and the mandate in force.

    Orders not yet filled count as if filled at `session`'s close (with the mandate's slippage
    and commission): every approval fills at the next close, so a second approval in the same
    session must be checked against a book that already holds the first (principle 11)."""
    mandate = mandates.current_mandate(con, owner_id, fund.id)
    b = books.book_at(con, owner_id, fund.id, fund.starting_capital, session)
    slip = mandate.limits.slippage_bps / 10_000
    commission = mandate.limits.commission_per_order
    quantity = {t: b.quantity(t) for t in b.positions}
    cash = b.cash
    traded = 0.0
    for o in pending_orders(con, owner_id, fund.id):
        m = prices.mark(o.ticker, session)
        if m is None:
            continue  # no price: the broker will reject it, and nothing can value it here
        if o.placed == session:
            traded += o.quantity * m.close
        if o.side is OrderSide.BUY:
            quantity[o.ticker] = quantity.get(o.ticker, 0.0) + o.quantity
            cash -= o.quantity * m.close * (1 + slip) + commission
        else:
            quantity[o.ticker] = quantity.get(o.ticker, 0.0) - o.quantity
            cash += o.quantity * m.close * (1 - slip) - commission
    if cash < 0:
        raise ValueError("orders waiting to fill cost more than the fund's cash: no new trade")
    holdings: list[limits.Holding] = []
    for t in sorted(quantity):
        if quantity[t] <= books.QUANTITY_EPSILON:
            continue
        mark = prices.mark(t, session)
        if mark is None:
            raise ValueError(f"{t} is held but has no close on or before {session}")
        holdings.append(limits.Holding(t, prices.company(t).sector, quantity[t], mark.close))
    nav = cash + sum(h.quantity * h.close for h in holdings)
    book = limits.Book(
        cash=cash,
        holdings=tuple(holdings),
        peak_nav=max(peak_nav(con, owner_id, fund.id) or nav, nav),
        traded_today=traded,
    )
    calendar = tuple(prices.sessions(None, session))
    quotes = {ticker: quote(prices, ticker, session)}
    return FundState(
        fund=fund,
        mandate=mandate,
        session=session,
        book=book,
        prices=limits.Prices(session=session, calendar=calendar, quotes=quotes),
        nav=nav,
    )


def run_check(
    state: FundState,
    ticker: str,
    sector: Any,
    *,
    size: float,
    direction: Direction,
    stage: LimitStage,
) -> tuple[LimitCheck, dict[str, object]]:
    """The limit checker on a target weight, with the inputs it read (for `limit_checks`)."""
    trade = limits.ProposedTrade(ticker=ticker, sector=sector, direction=direction, size=size)
    return (
        limits.check(state.book, trade, state.prices, state.mandate, stage),
        limits.inputs_record(state.book, trade, state.prices),
    )


def headroom(state: FundState, ticker: str, sector: Any) -> LimitCheck:
    """The largest weight every limit allows now (a buy of the whole fund, cut by the checker)."""
    trade = limits.ProposedTrade(ticker, sector, Direction.LONG, 1.0)
    return limits.check(state.book, trade, state.prices, state.mandate, LimitStage.PROPOSAL)


def book_view(state: FundState, prices: PriceBook) -> dict[str, Any]:
    nav = state.nav
    drawdown = nav / state.book.peak_nav - 1 if state.book.peak_nav > 0 else 0.0
    return {
        "session": state.session.isoformat(),
        "nav": fmt.format_usd(nav),
        "cash": fmt.format_usd(state.book.cash),
        "cash_weight": fmt.format_frac(state.book.cash / nav),
        "drawdown_from_peak": fmt.format_frac(drawdown),
        "holdings": [
            {
                "ticker": h.ticker,
                "sector": h.sector.value if h.sector else MISSING,
                "weight": fmt.format_frac(h.quantity * h.close / nav),
                "value": fmt.format_usd(h.quantity * h.close),
            }
            for h in sorted(state.book.holdings, key=lambda h: -h.quantity * h.close)
        ],
        "price_basis": "price return only",
        "build_id": prices.build_id,
    }


def mandate_view(m: Mandate) -> dict[str, Any]:
    lim = m.limits
    return {
        "version": m.version,
        "single_name_max": fmt.format_frac(lim.single_name_max),
        "sector_max": fmt.format_frac(lim.sector_max),
        "cash_floor": fmt.format_frac(lim.cash_floor),
        "order_max_share_of_average_daily_dollar_volume": fmt.format_frac(
            lim.order_max_adv_fraction
        ),
        "daily_turnover_max": fmt.format_frac(lim.daily_turnover_max),
        "shorts": "not allowed" if not lim.allow_shorts else "allowed",
        "drawdown_brake": fmt.format_frac(lim.drawdown_brake),
    }


def check_view(c: LimitCheck, current: float) -> dict[str, Any]:
    """A limit check as a model reads it: sentences, and the largest size every limit passes."""
    return {
        "stage": c.stage.value,
        "passed_at_the_proposed_size": c.passed,
        "limits": [r.sentence for r in c.results],
        "largest_size_every_limit_allows": fmt.format_frac(c.max_size),
        "no_trade_possible": abs(c.max_size - current) <= 1e-9,
    }


# --- Correlation -------------------------------------------------------------------------------


def returns(prices: PriceBook, ticker: str, window: Sequence[date]) -> list[float | None]:
    """Split-adjusted daily returns at each session of `window` after the first."""
    out: list[float | None] = []
    for prev, day in itertools.pairwise(window):
        a, b = prices.close(ticker, prev), prices.close(ticker, day)
        if a is None or b is None or not a > 0:
            out.append(None)
            continue
        out.append(b * prices.split_ratio(ticker, prev, day) / a - 1)
    return out


def pearson(xs: Sequence[float], ys: Sequence[float]) -> float | None:
    n = len(xs)
    mx, my = sum(xs) / n, sum(ys) / n
    sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys, strict=True))
    sxx = sum((x - mx) ** 2 for x in xs)
    syy = sum((y - my) ** 2 for y in ys)
    if not (sxx > 0 and syy > 0):
        return None
    return sxy / math.sqrt(sxx * syy)


@dataclass(frozen=True)
class Correlation:
    ticker: str
    value: float | None
    reason: str | None


def correlations(
    prices: PriceBook, ticker: str, holdings: Sequence[str], session: date, sessions: int
) -> list[Correlation]:
    """The name's return correlation with each holding over the last `sessions` sessions."""
    cal = prices.sessions(None, session)
    window = cal[-(sessions + 1) :]
    out: list[Correlation] = []
    if len(window) < sessions + 1:
        why = f"the build has fewer than {sessions} sessions of prices"
        return [Correlation(h, None, why) for h in holdings if h != ticker]
    mine = returns(prices, ticker, window)
    for h in holdings:
        if h == ticker:
            continue
        theirs = returns(prices, h, window)
        pairs = [(a, b) for a, b in zip(mine, theirs, strict=True)]
        if any(a is None or b is None for a, b in pairs):
            out.append(Correlation(h, None, f"not both traded on all of the last {sessions}"))
            continue
        xs = [a for a, _ in pairs if a is not None]
        ys = [b for _, b in pairs if b is not None]
        r = pearson(xs, ys)
        out.append(Correlation(h, r, None if r is not None else "a series with no variation"))
    return out


def correlation_view(cs: Sequence[Correlation], sessions: int) -> dict[str, Any]:
    return {
        "window": f"daily returns, last {fmt.format_count(sessions)} sessions",
        "with_holdings": [
            {"ticker": c.ticker, "correlation": fmt.format_score(c.value)}
            if c.value is not None
            else {"ticker": c.ticker, "correlation": MISSING, "why": c.reason}
            for c in cs
        ],
    }


# --- History -----------------------------------------------------------------------------------


def history(con: sqlite3.Connection, owner_id: str, fund_id: str, cik: str) -> list[dict[str, Any]]:
    """Earlier decisions on this company with their outcome reviews, and earlier debates on it
    that ended with no action, oldest first.

    A no action carries its reason code and who chose it (the analyst, or code), not the
    analyst's words and not its probability: prompts get structured history only (NEBULA.md N5),
    and the threshold code compares the probability with is never shown to a model."""
    rows = con.execute(
        "SELECT d.id, d.outcome, d.size, d.actor, d.exit_triggers_json, d.rowid,"
        " p.ticker, p.action,"
        " (SELECT e.session FROM ledger_events e WHERE e.owner_id = d.owner_id"
        "   AND e.event_type = 'decision' AND e.ref_kind = 'decision' AND e.ref_id = d.id) AS s,"
        " (SELECT e.seq FROM ledger_events e WHERE e.owner_id = d.owner_id"
        "   AND e.event_type = 'decision' AND e.ref_kind = 'decision' AND e.ref_id = d.id) AS seq"
        " FROM decisions d JOIN proposals p ON p.id = d.proposal_id AND p.owner_id = d.owner_id"
        " WHERE d.owner_id = ? AND p.fund_id = ? AND p.cik = ? ORDER BY d.created_at, d.rowid",
        (owner_id, fund_id, cik),
    ).fetchall()
    # Ordered by the ledger: a decision and a no action each have one event, and `seq` is the
    # fund's one order of events (stamps can tie). A decision always has its event (same
    # transaction); if one ever didn't, it sorts first, in the order it was written.
    items: list[tuple[int, int, dict[str, Any]]] = []  # (ledger seq, tie-break, entry)
    for r in rows:
        reviews = con.execute(
            "SELECT horizon_days, price_return, spy_price_return, exit_triggers_fired_json"
            " FROM outcome_reviews WHERE owner_id = ? AND decision_id = ? ORDER BY horizon_days",
            (owner_id, r["id"]),
        ).fetchall()
        items.append(
            (
                -1 if r["seq"] is None else int(r["seq"]),
                int(r["rowid"]),
                {
                    "session": r["s"],
                    "ticker": r["ticker"],
                    "action": r["action"],
                    "outcome": r["outcome"],
                    "by": "the limit checker" if r["actor"] == "limit_checker" else r["actor"],
                    "size": MISSING if r["size"] is None else fmt.format_frac(float(r["size"])),
                    "exit_triggers": [
                        trigger_words(t) for t in orjson.loads(r["exit_triggers_json"])
                    ],
                    "reviews": [
                        {
                            "horizon_days": int(v["horizon_days"]),
                            "return_since_fill": _frac(v["price_return"]),
                            "spy_return": _frac(v["spy_price_return"]),
                            "exit_triggers_fired": [
                                trigger_words(t)
                                for t in orjson.loads(v["exit_triggers_fired_json"])
                            ],
                        }
                        for v in reviews
                    ],
                },
            )
        )
    for e in ledger.events(con, owner_id, fund_id, types=(LedgerEventType.NO_ACTION,)):
        if e.payload.get("cik") != cik:
            continue
        forced = e.payload.get("forced") is True
        items.append(
            (
                e.seq,
                0,
                {
                    "session": None if e.session is None else e.session.isoformat(),
                    "ticker": e.payload.get("ticker"),
                    "action": e.payload.get("action"),
                    "outcome": "no action",
                    "by": NO_ACTION_BY_CODE if forced else NO_ACTION_BY_ANALYST,
                    "reason": e.payload.get("reason"),
                },
            )
        )
    items.sort(key=lambda x: (x[0], x[1]))
    return [entry for _, _, entry in items]


NO_ACTION_BY_ANALYST = "the analyst"
NO_ACTION_BY_CODE = "code: the analyst's probability was below the fund's threshold"


def _frac(v: float | None) -> str:
    return MISSING if v is None else fmt.format_frac(float(v))


# --- Exit triggers in words ----------------------------------------------------------------------

_TRIGGER_WORDS = {
    "stop_loss": "a stop-loss at {} since the fill",
    "take_profit": "take profit at {} since the fill",
    # "Trails by" carries the sign, so the gap is written unsigned: −0.15 trails by 15.0%.
    "lag_spy": "review if the return since the fill trails SPY's by {}",
}


def trigger_words(grammar: str) -> str:
    """A stored trigger (`stop_loss:-0.2`) as a model reads it: "a stop-loss at −20.0% since
    the fill" (WT-54: the live debate showed the code form copied into prose). Anything it can't
    read is passed through unchanged, and so is a lag_spy threshold that isn't a shortfall."""
    kind, _, threshold = grammar.partition(":")
    words = _TRIGGER_WORDS.get(kind)
    try:
        value = float(threshold)
    except ValueError:
        return grammar
    if words is None or not math.isfinite(value):
        return grammar
    if kind == "lag_spy":
        return grammar if value >= 0 else words.format(fmt.format_frac(-value))
    return words.format(fmt.format_frac(value))
