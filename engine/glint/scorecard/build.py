"""The scorecard, assembled on read (WT-63; docs/nebula/NEBULA.md N1, N2).

`scorecard(con, owner_id, fund, prices)` reads the fund's own rows and the saved-screen runs
through `con` (a read-only connection is enough: nothing is written), runs the shadow books
over the sessions the fund has processed, and returns the contract's `Scorecard`.

Every figure is a `ScoreValue` with its definition, or null with a reason (principle 3):
too little history is INSUFFICIENT_HISTORY, absent data MISSING_INPUT, a ratio whose
denominator is zero NEGATIVE_DENOMINATOR (shown as n/m).

| Book | What it is |
|---|---|
| fund | the fund's NAV snapshots, as stored |
| spy | starting capital × SPY's close ÷ SPY's close at inception (the fund's own SPY series) |
| equal_weight_screen | shadow book: the saved screens' stored results in equal weight |
| screen_rules | shadow book: top `top_n` by rank enter, below `exit_rank` leave |

The shadow books trade on the fund's current mandate (slippage, commission, limits) over the
fund's processed sessions, so every book covers the same sessions. Price return only (D18).
"""

import sqlite3
from collections.abc import Sequence
from datetime import date

from glint.contracts.api import CellNote
from glint.contracts.config import load_scorecard
from glint.contracts.enums import (
    LedgerEventType,
    NoteCode,
    ScorecardBookId,
    ScorecardNoticeCode,
)
from glint.contracts.fund import (
    BookHolding,
    BookPoint,
    Calibration,
    CalibrationBucket,
    MonthCost,
    NavPoint,
    Scorecard,
    ScorecardBook,
    ScorecardNotice,
    ScorecardProcess,
    ScorecardSettings,
    ScoreUnit,
    ScoreValue,
    ShadowRunUse,
)
from glint.fund import book as books
from glint.fund import ledger, store, views
from glint.fund import mandate as mandates
from glint.fund.prices import PriceBook
from glint.fund.risk import MIN_RETURNS, TRADING_DAYS_PER_YEAR
from glint.scorecard import read, shadow, stats

LABELS = {
    ScorecardBookId.FUND: "Fund",
    ScorecardBookId.SPY: "SPY",
    ScorecardBookId.EQUAL_WEIGHT_SCREEN: "Equal-weight screen (shadow book)",
    ScorecardBookId.SCREEN_RULES: "Screen-only rules (shadow book)",
}
CONVICTION_LABEL = "Conviction is not a probability"
DEBATE_STATUSES = (
    "approved", "resized", "rejected", "blocked", "withheld", "awaiting_decision", "running",
)  # fmt: skip


def _note(code: NoteCode, message: str) -> CellNote:
    return CellNote(code=code, message=message)


def _value(
    value: float | None, unit: ScoreUnit, definition: str, note: CellNote | None = None
) -> ScoreValue:
    return ScoreValue(value=value, unit=unit, definition=definition, note=note)


def _early(message: str) -> CellNote:
    return _note(NoteCode.INSUFFICIENT_HISTORY, message)


# --- one book's figures -------------------------------------------------------------------------

D_TOTAL = "Value at the latest session ÷ value at inception − 1. Price return only."
D_EXCESS = "This book's total return minus SPY's over the same sessions."
D_VOL = "Sample standard deviation of daily returns × √252."
D_SHARPE = "Mean daily return ÷ sample standard deviation of daily returns × √252; risk-free 0."
D_SE = "Approximate standard error of the Sharpe ratio: 1 ÷ √years, years = daily returns ÷ 252."
D_SORTINO = "Mean daily return ÷ downside deviation (target 0) × √252."
D_MDD = "Worst value ÷ highest value so far − 1, since inception."
D_TURNOVER = (
    "Gross value traded ÷ mean book value, per five sessions (a week); needs one full week."
)


def book(
    book_id: ScorecardBookId,
    points: Sequence[tuple[date, float, float]],
    spy_total: float | None,
    traded: float | None,
    settings: ScorecardSettings,
    *,
    start: date | None,
    holdings: list[BookHolding],
    runs: list[ShadowRunUse] | None = None,
    idle: CellNote | None = None,
) -> ScorecardBook:
    """`idle`: the book has nothing to show (no screen run, no ranks, no benchmark close): every
    figure is null with this reason rather than a flat line that reads as a 0% return."""
    values = [v for _, v, _ in points]
    rets = stats.daily_returns(values)
    n = len(rets)

    def gated(
        compute: float | None, unit: ScoreUnit, definition: str, why: CellNote | None
    ) -> ScoreValue:
        if idle is not None:
            return _value(None, unit, definition, idle)
        return _value(compute if why is None else None, unit, definition, why)

    one = _early("One session so far; a return needs two.") if n < 1 else None
    total = None if one else stats.total_return(values)
    if one is not None or spy_total is None:
        excess_why = one or _note(NoteCode.MISSING_INPUT, "SPY has no return over these sessions.")
        excess = None
    else:
        excess_why, excess = None, (total or 0.0) - spy_total

    vol_why = (
        _early(f"{n} daily returns; volatility needs at least {MIN_RETURNS}.")
        if n < MIN_RETURNS
        else None
    )
    ratio_why = (
        _early(
            f"{n} daily returns; a Sharpe or Sortino ratio needs at least {settings.min_sessions}."
        )
        if n < settings.min_sessions
        else None
    )
    sharpe = sortino = None
    sharpe_why = sortino_why = ratio_why
    if ratio_why is None:
        sharpe, sortino = stats.sharpe(rets), stats.sortino(rets)
        if sharpe is None:
            sharpe_why = _note(NoteCode.NEGATIVE_DENOMINATOR, "The daily returns never varied.")
        if sortino is None:
            sortino_why = _note(NoteCode.NEGATIVE_DENOMINATOR, "No down day yet.")
    turnover_why = (
        None
        if traded is not None and len(values) >= stats.SESSIONS_PER_WEEK
        else _early(
            f"{len(values)} session{'' if len(values) == 1 else 's'}; a weekly rate needs at"
            f" least {stats.SESSIONS_PER_WEEK} (one week)."
        )
    )

    return ScorecardBook(
        id=book_id,
        label=LABELS[book_id],
        shadow=book_id is not ScorecardBookId.FUND,
        start=start,
        points=[BookPoint(session=s, value=v, cash=c) for s, v, c in points],
        total_return=gated(total, "frac", D_TOTAL, one),
        excess_return_vs_spy=gated(excess, "frac", D_EXCESS, excess_why),
        volatility=gated(None if vol_why else stats.volatility(rets), "frac", D_VOL, vol_why),
        sharpe=gated(sharpe, "x", D_SHARPE, sharpe_why),
        sharpe_standard_error=gated(
            None if sharpe_why else stats.sharpe_standard_error(n), "x", D_SE, sharpe_why
        ),
        sortino=gated(sortino, "x", D_SORTINO, sortino_why),
        max_drawdown=gated(
            stats.max_drawdown(values), "frac", D_MDD, None if values else _early("No sessions.")
        ),
        weekly_turnover=gated(
            None if turnover_why else stats.weekly_turnover(traded or 0.0, values),
            "frac",
            D_TURNOVER,
            turnover_why,
        ),
        holdings=holdings,
        runs=runs or [],
    )


def _shadow_holdings(
    result: shadow.ShadowResult, prices: PriceBook, session: date
) -> list[BookHolding]:
    value = result.points[-1][1]
    out: list[BookHolding] = []
    for t, q in sorted(result.holdings.items()):
        m = prices.mark(t, session)
        notes: dict[str, CellNote] = {}
        if m is None:
            notes["weight"] = _note(NoteCode.MISSING_INPUT, f"{t} has no close to value it at")
        elif m.frozen:  # as the fund flags a name that stopped trading (TICKER_FROZEN)
            notes["weight"] = _note(
                NoteCode.STALE_DATA,
                f"{t} has no close on {session}: valued at its last close, {m.close_date}.",
            )
        out.append(
            BookHolding(
                ticker=t,
                cik=prices.company(t).cik,
                weight=None if m is None else q * m.close / value,
                rank=result.entry_ranks.get(t),
                notes=notes,
            )
        )
    return out


def _uses(result: shadow.ShadowResult) -> list[ShadowRunUse]:
    return [
        ShadowRunUse(
            screen_id=u.run.screen_id,
            screen_name=u.run.screen_name,
            run_id=u.run.run_id,
            build_id=u.run.build_id,
            run_at=u.run.run_at,
            first_session=u.first_session,
            last_session=u.last_session,
            sessions=u.sessions,
            carried_forward=u.sessions - 1,
            ranked=u.run.ranked,
        )
        for u in sorted(result.uses.values(), key=lambda u: (u.first_session, u.run.run_at))
    ]


# --- process ------------------------------------------------------------------------------------


def holding_sessions(
    con: sqlite3.Connection, owner_id: str, fund: store.FundRecord, sessions: Sequence[date]
) -> list[int]:
    """Sessions each position was held: from the session its first fill landed to the session
    it was sold out, or to the latest session if still held. Folded from the ledger's fills and
    splits, as the fund's own book is."""
    events = ledger.events(
        con, owner_id, fund.id, types=(LedgerEventType.FILL, LedgerEventType.SPLIT_ADJUSTMENT)
    )
    rows = {f.id: f for f in books.fills(con, owner_id, fund.id)}
    index = {s: i for i, s in enumerate(sessions)}
    state = books.BookState(fund.starting_capital)
    opened: dict[str, date] = {}
    held: list[int] = []
    for e in events:
        before = set(state.positions)
        state = books.fold_one(state, e, rows)
        if e.session is None or e.session not in index:
            continue
        for t in set(state.positions) - before:
            opened[t] = e.session
        for t in before - set(state.positions):
            held.append(index[e.session] - index[opened.pop(t)])
    last = len(sessions) - 1
    held.extend(last - index[s] for s in opened.values())
    return held


def process(
    con: sqlite3.Connection, owner_id: str, fund: store.FundRecord, sessions: Sequence[date]
) -> ScorecardProcess:
    rows = read.debates(con, owner_id, fund.id)
    counts: dict[str, int] = dict.fromkeys(DEBATE_STATUSES, 0)
    for d in rows:
        counts[d.status] = counts.get(d.status, 0) + 1
    decisions = sum(1 for d in rows if d.decided)
    turns = sum(d.turns for d in rows)
    cost = sum(d.cost_usd for d in rows)
    held = holding_sessions(con, owner_id, fund, sessions)
    no_debates = _early("No debates yet.")
    return ScorecardProcess(
        debates=counts,
        decisions=decisions,
        average_holding_sessions=_value(
            sum(held) / len(held) if held else None,
            "sessions",
            "Sessions from a position's first fill to the session it was sold out (to the latest"
            " session if still held), averaged over positions.",
            None if held else _early("No position yet."),
        ),
        orders_cut=_value(
            float(sum(1 for d in rows if d.cut)) if rows else None,
            "count",
            "Debates where a limit check failed and the checker allowed a smaller trade.",
            None if rows else no_debates,
        ),
        withheld_turn_rate=_value(
            sum(d.withheld_turns for d in rows) / turns if turns else None,
            "frac",
            "Agent turns withheld (failed grounding twice) ÷ all agent turns.",
            None if turns else _early("No agent turns yet."),
        ),
        cost_total=_value(
            cost if rows else None,
            "usd",
            "Model cost of every debate turn (llm_calls; a cache hit is $0).",
            None if rows else no_debates,
        ),
        cost_per_decision=_value(
            cost / decisions if decisions else None,
            "usd",
            "Model cost of every debate turn ÷ decisions by a person or the PM.",
            None if decisions else _early("No decision yet."),
        ),
        cost_by_month=[
            MonthCost(month=m, cost_usd=c, calls=n)
            for m, c, n in read.cost_by_month(con, owner_id, fund.id)
        ],
    )


# --- calibration --------------------------------------------------------------------------------


def calibration(
    debates: Sequence[read.DebateRow], matured: Sequence[read.Matured], settings: ScorecardSettings
) -> Calibration:
    """Conviction buckets until a matured decision carries WT-64's `p_thesis`; from then, the
    Brier score of `p_thesis` over the decisions that have one, beside always answering 0.5."""
    by_decision = {d.decision_id: d for d in debates if d.decision_id is not None}
    scored = [(by_decision[m.decision_id], m) for m in matured if m.decision_id in by_decision]
    probs = [(d.p_thesis, m.right) for d, m in scored if d.p_thesis is not None]
    use_brier = bool(probs)
    pairs = probs if use_brier else [
        (d.conviction, m.right) for d, m in scored if d.conviction is not None
    ]  # fmt: skip
    what = "p_thesis" if use_brier else "conviction"
    right = "that beat SPY at the review (a sale: the name then lagged SPY)"
    buckets = [
        CalibrationBucket(
            low=b.low,
            high=b.high,
            matured=b.n,
            beat_spy=b.hits,
            share_beat_spy=_value(
                b.share,
                "frac",
                f"Share of matured decisions with {what} in this bucket {right}.",
                None if b.n else _early("No matured decision in this bucket."),
            ),
        )
        for b in stats.calibration_buckets(pairs, settings.conviction_buckets)
    ]
    brier = half = None
    if use_brier:
        d_brier = f"Mean of (p_thesis − outcome)², outcome 1 for a decision {right}, else 0."
        brier = _value(stats.brier(probs), "x", d_brier)
        half = _value(
            stats.brier([(0.5, hit) for _, hit in probs]),
            "x",
            "The Brier score of always answering 0.5 over the same decisions.",
        )
    return Calibration(
        method="brier" if use_brier else "conviction_buckets",
        label="Brier score of p_thesis" if use_brier else CONVICTION_LABEL,
        horizon_days=settings.calibration_horizon_days,
        matured=len(pairs),
        buckets=buckets,
        brier=brier,
        brier_always_half=half,
    )


# --- the scorecard ------------------------------------------------------------------------------


def _plural(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


def _notice(
    code: ScorecardNoticeCode, message: str, book_id: ScorecardBookId | None = None
) -> ScorecardNotice:
    return ScorecardNotice(code=code, message=message, book=book_id)


def _spy_points(nav: Sequence[NavPoint], capital: float) -> list[tuple[date, float, float]] | None:
    """Starting capital × SPY's close ÷ its close at inception, from the fund's own NAV
    snapshots. None when a session has no SPY close: nothing is carried or filled in."""
    closes = [p.spy_close for p in nav]
    if not closes or closes[0] is None:
        return None
    out: list[tuple[date, float, float]] = []
    for p in nav:
        if p.spy_close is None:
            return None
        out.append((p.session, capital * p.spy_close / closes[0], 0.0))
    return out


def _fund_book(
    con: sqlite3.Connection,
    owner_id: str,
    fund: store.FundRecord,
    *,
    prices: PriceBook,
    nav: Sequence[NavPoint],
    spy_total: float | None,
    cfg: ScorecardSettings,
    idle: CellNote | None = None,
) -> ScorecardBook:
    fills = books.fills(con, owner_id, fund.id)  # fills on the ledger, in order
    _, positions, _ = views.positions(con, owner_id, fund, prices)
    return book(
        ScorecardBookId.FUND,
        [(p.session, p.nav, p.cash) for p in nav],
        spy_total,
        sum(f.quantity * f.price for f in fills),
        cfg,
        start=fills[0].session if fills else None,
        holdings=[
            BookHolding(
                ticker=p.ticker,
                cik=p.cik,
                weight=p.weight,
                notes={"weight": p.notes["weight"]} if "weight" in p.notes else {},
            )
            for p in positions
        ],
        idle=idle,
    )


def _shadow_book(
    book_id: ScorecardBookId,
    result: shadow.ShadowResult,
    runs: Sequence[shadow.ScreenRun],
    *,
    prices: PriceBook,
    spy_total: float | None,
    cfg: ScorecardSettings,
    unpriced: CellNote | None = None,
) -> tuple[ScorecardBook, list[ScorecardNotice]]:
    """One shadow book and what it has to admit: sessions with no run, runs without ranks,
    runs carried forward. `unpriced`: the build can't price the fund's sessions, so the book
    wasn't run at all."""
    ranked_only = book_id is ScorecardBookId.SCREEN_RULES
    idle: CellNote | None = None
    if unpriced is not None:
        idle = unpriced
    elif not runs:
        idle = _note(NoteCode.MISSING_INPUT, "No saved-screen run is stored yet.")
    elif ranked_only and not any(r.ranked for r in runs):
        idle = _note(
            NoteCode.MISSING_INPUT,
            "No stored run kept its rank order: runs from before the rank order was stored,"
            " or screens with no rank block.",
        )
    elif not result.uses:
        idle = _note(
            NoteCode.MISSING_INPUT,
            "Every stored run is dated after the latest session; none can be used yet.",
        )
    notices: list[ScorecardNotice] = []
    if result.sessions_without_run:
        notices.append(
            _notice(
                ScorecardNoticeCode.NO_SCREEN_RUN,
                f"For {_plural(result.sessions_without_run, 'session')} no screen run was dated"
                " on or before the session: the book held cash and nothing was filled in.",
                book_id,
            )
        )
    unranked = sum(1 for r in runs if not r.ranked)
    if ranked_only and unranked:
        notices.append(
            _notice(
                ScorecardNoticeCode.NO_RANKS,
                f"{_plural(unranked, 'stored run')} kept no rank order and"
                f" {'is' if unranked == 1 else 'are'} not used"
                f" ({_plural(result.sessions_unranked, 'session')} with only unranked runs)."
                " A run is never re-ranked on a later build.",
                book_id,
            )
        )
    carried = result.sessions_carried
    if carried:
        notices.append(
            _notice(
                ScorecardNoticeCode.CARRIED_FORWARD,
                f"{_plural(carried, 'session')} had no new screen run: the last run was carried"
                " forward.",
                book_id,
            )
        )
    latest = result.points[-1][0] if result.points else None
    made = book(
        book_id,
        result.points,
        spy_total,
        result.traded,
        cfg,
        start=result.first_fill,
        holdings=_shadow_holdings(result, prices, latest) if latest else [],
        runs=_uses(result),
        idle=idle,
    )
    return made, notices


def _honesty(
    cal: Calibration, matured: int, days: int, returns: int, cfg: ScorecardSettings
) -> list[ScorecardNotice]:
    out: list[ScorecardNotice] = []
    if cal.method == "conviction_buckets":
        out.append(
            _notice(
                ScorecardNoticeCode.CONVICTION_NOT_PROBABILITY,
                f"{CONVICTION_LABEL}: the buckets show how often decisions at each conviction"
                " beat SPY, not how well a probability was calibrated.",
            )
        )
    if matured < cfg.too_early_matured_decisions or days < cfg.too_early_days:
        out.append(
            _notice(
                ScorecardNoticeCode.TOO_EARLY,
                f"Too early to tell: {_plural(matured, 'matured decision')} (the scorecard waits"
                f" for {cfg.too_early_matured_decisions}) and {_plural(days, 'day')} since"
                f" inception (it waits for {cfg.too_early_days}).",
            )
        )
    if returns < cfg.min_sessions:
        years = cfg.min_sessions / TRADING_DAYS_PER_YEAR
        out.append(
            _notice(
                ScorecardNoticeCode.NO_RISK_RATIOS,
                f"{_plural(returns, 'daily return')} so far: returns are shown, Sharpe and"
                f" Sortino are not until {cfg.min_sessions} (about {years:.2f} years, where a"
                " Sharpe ratio's standard error is still about"
                f" {stats.sharpe_standard_error(cfg.min_sessions):.1f}).",
            )
        )
    return out


def scorecard(
    con: sqlite3.Connection,
    owner_id: str,
    fund: store.FundRecord,
    prices: PriceBook,
    settings: ScorecardSettings | None = None,
) -> Scorecard:
    cfg = settings or load_scorecard().scorecard
    nav = views.nav_points(con, owner_id, fund.id)
    sessions = [p.session for p in nav]
    latest = sessions[-1] if sessions else None
    mandate = mandates.current_mandate(con, owner_id, fund.id)
    runs = read.screen_runs(con, owner_id)
    notices = [
        _notice(
            ScorecardNoticeCode.SHADOW_BOOKS,
            "The equal-weight screen and screen-only rules are shadow books: they start at the"
            " fund's inception and move forward with it, on stored screen runs. They are not"
            " backtests.",
        )
    ]

    empty = None if latest else _early("The fund has no processed session yet.")
    spy_points = _spy_points(nav, fund.starting_capital)
    spy_total = stats.total_return([v for _, v, _ in spy_points]) if spy_points else None
    no_spy = _note(NoteCode.MISSING_INPUT, "SPY has no close on a session since inception.")
    all_books = [
        _fund_book(
            con, owner_id, fund, prices=prices, nav=nav, spy_total=spy_total, cfg=cfg, idle=empty
        ),
        book(
            ScorecardBookId.SPY,
            spy_points or [],
            spy_total,
            0.0,
            cfg,
            start=sessions[0] if spy_points else None,
            holdings=[],
            idle=empty or (None if spy_points else no_spy),
        ),
    ]
    plans = (
        (
            ScorecardBookId.EQUAL_WEIGHT_SCREEN,
            shadow.equal_weight(sessions, prices, mandate.limits.cash_floor, cfg.rebalance_day),
        ),
        (
            ScorecardBookId.SCREEN_RULES,
            shadow.screen_rules(prices, mandate, cfg.top_n, cfg.exit_rank),
        ),
    )
    # A build that ends before the fund's latest session can't price those sessions: a shadow
    # book marked at carried-forward closes would be a flat line that reads as a result.
    unpriced = empty
    if latest is not None and (not prices.calendar or prices.latest < latest):
        ends = prices.latest if prices.calendar else "no session"
        unpriced = _note(
            NoteCode.MISSING_INPUT,
            f"Build {prices.build_id}'s prices end at {ends}, before the fund's latest session"
            f" ({latest}): the shadow books need every session's closes.",
        )
    for book_id, decide in plans:
        result = shadow.ShadowResult()
        if unpriced is None:
            result = shadow.simulate(
                sessions,
                fund.starting_capital,
                runs,
                prices,
                mandate,
                decide=decide,
                ranked_only=book_id is ScorecardBookId.SCREEN_RULES,
            )
        made, said = _shadow_book(
            book_id, result, runs, prices=prices, spy_total=spy_total, cfg=cfg, unpriced=unpriced
        )
        all_books.append(made)
        notices += said

    debates = read.debates(con, owner_id, fund.id)
    matured = read.matured(con, owner_id, fund.id, cfg.calibration_horizon_days)
    cal = calibration(debates, matured, cfg)
    days = (latest - fund.inception).days if latest else 0
    notices += _honesty(cal, len(matured), days, max(len(sessions) - 1, 0), cfg)
    return Scorecard(
        fund_id=fund.id,
        inception=fund.inception,
        session=latest,
        sessions=len(sessions),
        days=days,
        matured_decisions=len(matured),
        settings=cfg,
        books=all_books,
        process=process(con, owner_id, fund, sessions),
        calibration=cal,
        notices=notices,
    )
