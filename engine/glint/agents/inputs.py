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
  NEBULA.md N5), and earlier holding reviews (what they answered, and who chose it).
- **A holding review** (WT-66): the position and the looks the fund has taken at it, the last
  decision's choices as structure, the evidence no look has read, the digest figures from a
  filing no look has read, and the regime figures.

Every figure is formatted with `glint.llm.format`, as the page shows it, so a model that quotes
a figure writes exactly what the source holds (and grounding can check it). Agents never see a
stress score (D9): nothing here reads `calls/`.
"""

import bisect
import itertools
import math
import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any, Protocol

import orjson
from pydantic import ValidationError

from glint.agents import store
from glint.agents import triggers as tr
from glint.agents.roles import AnalystAnswer, stored_answer
from glint.contracts.enums import (
    AgentRole,
    DebateStatus,
    Direction,
    LedgerEventType,
    LimitStage,
    OrderSide,
    ProposalAction,
)
from glint.contracts.fund import Mandate
from glint.contracts.room import LimitCheck, ReviewTrigger
from glint.evidence.models import EvidenceItem, EvidenceKind
from glint.fund import book as books
from glint.fund import ledger, limits
from glint.fund import mandate as mandates
from glint.fund.broker import pending_orders
from glint.fund.prices import PriceBook
from glint.fund.reviews import parse_trigger
from glint.fund.store import FundRecord
from glint.llm import format as fmt
from glint.llm.batch import BatchRun
from glint.llm.ladder import Work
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


def check_view(c: LimitCheck, current: float, proposed: float | None = None) -> dict[str, Any]:
    """A limit check as a model reads it: sentences, and how far every limit lets the trade go.
    For a buy or an add that is the largest size. For a trim or a sell (`proposed` below the
    current weight) the checker's `max_size` is the furthest the holding may be cut, so it is
    named the smallest (WT-66: a recorded PM read "largest size 0.0%" on a trim and had to
    reason its way past it). The direction is the proposal's, never inferred from the answer:
    an add on a holding already past a limit gets a `max_size` below its weight too."""
    cut = proposed is not None and proposed < current - 1e-9
    bound = "smallest_size_every_limit_allows" if cut else "largest_size_every_limit_allows"
    return {
        "stage": c.stage.value,
        "passed_at_the_proposed_size": c.passed,
        "limits": [r.sentence for r in c.results],
        bound: fmt.format_frac(c.max_size),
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
        "SELECT d.id, d.proposal_id, d.outcome, d.size, d.actor, d.exit_triggers_json, d.rowid,"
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
        action = r["action"]
        if action == ProposalAction.HOLD.value:
            # A holding review opens at hold; what was decided is the trade its analyst proposed.
            traded = _decided_proposal(con, owner_id, r["proposal_id"])
            action = action if traded is None else traded.action.value
        items.append(
            (
                -1 if r["seq"] is None else int(r["seq"]),
                int(r["rowid"]),
                {
                    "session": r["s"],
                    "ticker": r["ticker"],
                    "action": action,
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
    for e in ledger.events(con, owner_id, fund_id, types=(LedgerEventType.REVIEW,)):
        if e.payload.get("cik") != cik:
            continue
        entry = {
            "session": None if e.session is None else e.session.isoformat(),
            "ticker": e.payload.get("ticker"),
            "action": "review",
            "outcome": review_outcome(e.payload),
            "by": review_by(e.payload),
        }
        if e.payload.get("reason") is not None:
            entry["reason"] = e.payload["reason"]
        items.append((e.seq, 0, entry))
    items.sort(key=lambda x: (x[0], x[1]))
    return [entry for _, _, entry in items]


NO_ACTION_BY_ANALYST = "the analyst"
NO_ACTION_BY_CODE = "code: the analyst's probability was below the fund's threshold"
HOLD_BY_CODE = "code: the trade cited nothing newer than the last look"


def review_outcome(payload: dict[str, Any]) -> str:
    """A REVIEW event's answer in words: "hold", or the trade the review proposed."""
    if payload.get("hold") is True:
        return "hold"
    return f"{payload.get('answer')} proposed"


def review_by(payload: dict[str, Any]) -> str:
    """Who chose a review's outcome: the analyst, or the rule code applied."""
    if payload.get("forced") is not True:
        return NO_ACTION_BY_ANALYST
    return NO_ACTION_BY_CODE if payload.get("reason") == "LOW_PROBABILITY" else HOLD_BY_CODE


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


# --- Holding reviews (WT-66) ---------------------------------------------------------------------
#
# What a review reads about the holding, built in code. A review carries structure, never an
# earlier debate's prose (NEBULA.md N5): the last decision's choices and its kill criteria and
# key unknowns as fields, the evidence that is new, and figures. It never carries a thesis, a
# variant view, a case against, a risk manager's concerns or anyone's reasons.


@dataclass(frozen=True)
class Evidence:
    """What an evidence source found for one company, and anything it couldn't read."""

    items: tuple[EvidenceItem, ...] = ()
    notes: tuple[str, ...] = ()
    incomplete: frozenset[str] = frozenset()
    """Accessions whose text couldn't all be read this time (a fetch or a labelling that
    failed). A review lists such a filing, and the next review reads what is still unread."""


class EvidenceSource(Protocol):
    """Where a review's evidence comes from: WT-65's `glint evidence`, or planted in a test."""

    def filings(self, ticker: str, since: date) -> list[tr.Filing]:
        """Every kept filing accepted on or after `since`, with the session it is available
        from. Fetches no document and asks no model: this is all the triggers read."""
        ...

    def items(
        self,
        ticker: str,
        since: date,
        *,
        run_id: str | None,
        work: Work = Work.REQUESTED,
        labels: BatchRun | None = None,
    ) -> Evidence:
        """The same filings as evidence items with their text. May fetch documents and ask the
        fast model which press-release sentences are about the outlook, as `work` (the room's:
        the spend ladder may hold a label back, and it then stays unlabelled with its reason).
        `labels`, a batch not yet submitted: the label calls are queued in it instead, and what
        comes back is a collection pass, to be thrown away."""
        ...


@dataclass(frozen=True)
class PositionDecision:
    """One decision the position rests on, with the fill of its order."""

    decision_id: str
    proposal_id: str
    session: date  # the session it was decided at
    mode: str
    actor: str
    outcome: str
    size: float | None
    exit_triggers: tuple[str, ...]  # as the decision stored them (WT-26's grammar)
    fill_price: float
    fill_session: date
    analyst: AnalystAnswer | None  # the proposal as decided; None if it can't be read


@dataclass(frozen=True)
class Look:
    """One time the fund looked at the holding: a decision that traded it, or a review."""

    session: date
    seq: int
    review: bool
    accessions: frozenset[str]  # the filings the digest it read drew on
    evidence_shown: frozenset[str] = frozenset()  # filing ids a review listed
    items_shown: frozenset[str] = frozenset()  # every evidence item a review was shown
    incomplete: frozenset[str] = frozenset()  # filing ids listed whose text wasn't all shown
    failed: bool = False  # a review that was withheld: it asked, and nothing was answered


@dataclass(frozen=True)
class Position:
    """A holding since it was opened: its decisions and every look at it, oldest first."""

    ticker: str
    cik: str
    decisions: tuple[PositionDecision, ...]
    looks: tuple[Look, ...]

    @property
    def opened(self) -> date:
        return self.decisions[0].session

    @property
    def basis(self) -> PositionDecision:
        """The latest decision that traded the position: the thesis as last stated."""
        return self.decisions[-1]

    @property
    def last_look(self) -> Look:
        return self.looks[-1]

    @property
    def seen_accessions(self) -> frozenset[str]:
        return frozenset[str]().union(*(look.accessions for look in self.looks))

    @property
    def last_answered(self) -> Look:
        """The last look that read something: a decision, or a review that answered. A
        withheld review counts for when the next is due (so a failing review isn't retried every
        session) but not for what the fund has read."""
        return next(look for look in reversed(self.looks) if not look.failed)

    @property
    def seen_filings(self) -> frozenset[str]:
        """Filing ids that no longer make the holding due: those a review listed (answered or
        not), and those whose figures a look's digest already carried."""
        shown = frozenset[str]().union(*(look.evidence_shown for look in self.looks))
        return shown | {filing_id(a) for a in self.seen_accessions}

    @property
    def closed_filings(self) -> frozenset[str]:
        """Filings whose text no review needs to show again: listed by a review that showed all
        of it, or carried by a look's digest. A filing listed while its text couldn't be fetched,
        its outlook sentences couldn't be found, or the cap cut it, stays open."""
        closed = frozenset[str]().union(
            *(look.evidence_shown - look.incomplete for look in self.looks)
        )
        return closed | {filing_id(a) for a in self.seen_accessions}

    @property
    def seen_items(self) -> frozenset[str]:
        """Every evidence item a review has been shown."""
        return frozenset[str]().union(*(look.items_shown for look in self.looks))


def filing_id(accession: str) -> str:
    """WT-65's id for a bare filing."""
    return f"{EvidenceKind.FILING.value}:{accession}"


def _opening_payload(con: sqlite3.Connection, owner_id: str, proposal_id: str) -> dict[str, Any]:
    row = con.execute(
        "SELECT payload_json FROM ledger_events WHERE owner_id = ? AND event_type = 'proposal'"
        " AND ref_kind = 'proposal' AND ref_id = ?",
        (owner_id, proposal_id),
    ).fetchone()
    return {} if row is None else orjson.loads(row["payload_json"])


def _decided_proposal(
    con: sqlite3.Connection, owner_id: str, proposal_id: str
) -> AnalystAnswer | None:
    """The analyst's last answer in a decided debate, as structure; None when it can't be read."""
    turn = store.read(con, owner_id, proposal_id).latest(AgentRole.ANALYST)
    if turn is None or turn.output is None:
        return None
    try:
        answer = stored_answer(AgentRole.ANALYST, turn.output)
    except ValidationError:
        return None
    return answer if isinstance(answer, AnalystAnswer) else None


def position(
    con: sqlite3.Connection, owner_id: str, fund: FundRecord, ticker: str, session: date
) -> Position | None:
    """The holding in `ticker` at `session`, since it was last opened. None when the fund
    doesn't hold it, or holds it with no decision on record (an order placed without a debate):
    there is nothing a review could measure it against."""
    fill_rows = {f.id: f for f in books.fills(con, owner_id, fund.id)}
    book = books.BookState(fund.starting_capital)
    held: list[books.FillRecord] = []
    moves = (LedgerEventType.FILL, LedgerEventType.SPLIT_ADJUSTMENT)
    for e in ledger.events(con, owner_id, fund.id, types=moves):
        if e.session is None or e.session > session:
            continue
        book = books.fold_one(book, e, fill_rows)
        f = fill_rows.get(e.ref_id or "") if e.event_type is LedgerEventType.FILL else None
        if f is None or f.ticker != ticker:
            continue
        if book.quantity(ticker) <= books.QUANTITY_EPSILON:
            held = []  # sold out: a later buy opens a new position
        else:
            held.append(f)
    first_fill: dict[str, books.FillRecord] = {}
    for f in held:
        first_fill.setdefault(f.order_id, f)
    if not first_fill:
        return None
    marks = ",".join("?" * len(first_fill))
    rows = con.execute(
        "SELECT d.id, d.proposal_id, d.mode, d.actor, d.outcome, d.size, d.exit_triggers_json,"
        " o.id AS order_id, p.cik, e.session AS decided, e.seq AS seq"
        " FROM orders o JOIN decisions d ON d.id = o.decision_id AND d.owner_id = o.owner_id"
        " JOIN proposals p ON p.id = d.proposal_id AND p.owner_id = d.owner_id"
        " JOIN ledger_events e ON e.owner_id = d.owner_id AND e.event_type = 'decision'"
        "  AND e.ref_kind = 'decision' AND e.ref_id = d.id"
        f" WHERE o.owner_id = ? AND o.id IN ({marks}) ORDER BY e.seq",
        (owner_id, *first_fill),
    ).fetchall()
    if not rows:
        return None
    decisions: list[PositionDecision] = []
    looks: list[Look] = []
    for r in rows:
        fill = first_fill[r["order_id"]]
        decisions.append(
            PositionDecision(
                decision_id=r["id"],
                proposal_id=r["proposal_id"],
                session=date.fromisoformat(r["decided"]),
                mode=r["mode"],
                actor=r["actor"],
                outcome=r["outcome"],
                size=None if r["size"] is None else float(r["size"]),
                exit_triggers=tuple(str(t) for t in orjson.loads(r["exit_triggers_json"])),
                fill_price=fill.price,
                fill_session=fill.session,
                analyst=_decided_proposal(con, owner_id, r["proposal_id"]),
            )
        )
        opened = _opening_payload(con, owner_id, r["proposal_id"])
        looks.append(
            Look(
                session=decisions[-1].session,
                seq=int(r["seq"]),
                review=False,
                accessions=frozenset(str(a) for a in opened.get("accessions", [])),
            )
        )
    cik, first_seq = str(rows[0]["cik"]), int(rows[0]["seq"])
    answered: set[str] = set()
    for e in ledger.events(con, owner_id, fund.id, types=(LedgerEventType.REVIEW,)):
        if e.payload.get("cik") != cik or e.seq < first_seq:
            continue
        if e.session is None or e.session > session:
            continue
        answered.add(str(e.payload.get("proposal_id")))
        looks.append(
            Look(
                session=e.session,
                seq=e.seq,
                review=True,
                accessions=frozenset(str(a) for a in e.payload.get("accessions", [])),
                evidence_shown=frozenset(str(i) for i in e.payload.get("evidence_shown", [])),
                items_shown=frozenset(str(i) for i in e.payload.get("evidence_items", [])),
                incomplete=frozenset(str(i) for i in e.payload.get("evidence_incomplete", [])),
            )
        )
    # A review that opened and was withheld (a turn failed grounding twice, or the debate
    # stopped on an error) has no REVIEW event. It still counts as a look for when the next is
    # due; what it listed stays unread.
    for e in ledger.events(con, owner_id, fund.id, types=(LedgerEventType.PROPOSAL,)):
        if e.payload.get("kind") != "review" or e.payload.get("cik") != cik:
            continue
        if e.seq < first_seq or e.session is None or e.session > session:
            continue
        if e.ref_id is None or e.ref_id in answered:
            continue
        if store.read(con, owner_id, e.ref_id).status is not DebateStatus.WITHHELD:
            continue
        listed = frozenset(str(i) for i in e.payload.get("evidence_listed", []))
        looks.append(
            Look(
                session=e.session,
                seq=e.seq,
                review=True,
                accessions=frozenset(),
                evidence_shown=listed,
                incomplete=listed,
                failed=True,
            )
        )
    looks.sort(key=lambda look: look.seq)
    return Position(ticker=ticker, cik=cik, decisions=tuple(decisions), looks=tuple(looks))


# --- What code measures about a holding -----------------------------------------------------------


def return_since_fill(
    prices: PriceBook, ticker: str, d: PositionDecision, day: date
) -> tuple[float, float | None] | None:
    """(the price return since the decision's fill at `day`'s close, SPY's over the same
    sessions), as WT-26's outcome reviews measure them. None on or before the fill session."""
    if day <= d.fill_session:
        return None
    mark = prices.mark(ticker, day)
    if mark is None:
        return None
    ret = mark.close * prices.split_ratio(ticker, d.fill_session, day) / d.fill_price - 1
    a, b = prices.close(prices.benchmark, d.fill_session), prices.close(prices.benchmark, day)
    return ret, (None if a is None or b is None or not a > 0 else b / a - 1)


@dataclass(frozen=True)
class TriggerState:
    """One exit trigger at a session: whether a close since the fill reached it, and how far
    the latest close is from it."""

    text: str  # WT-26's grammar
    words: str
    fired: date | None  # the first close that reached it
    gap: float | None  # at the session: fractions of return still to go


def _gap(prices: PriceBook, ticker: str, d: PositionDecision, text: str, day: date) -> float | None:
    t = parse_trigger(text)
    r = return_since_fill(prices, ticker, d, day)
    return None if t is None or r is None else tr.exit_trigger_gap(t.kind, t.threshold, *r)


def trigger_state(
    prices: PriceBook, ticker: str, d: PositionDecision, text: str, session: date
) -> TriggerState | None:
    """The trigger measured from `d`'s fill through `session`. None: not in the grammar, so code
    can't evaluate it (never guessed)."""
    if parse_trigger(text) is None:
        return None
    fired: date | None = None
    gap: float | None = None
    for day in prices.sessions(d.fill_session, session):
        gap = _gap(prices, ticker, d, text, day)
        if fired is None and gap is not None and gap <= 0:
            fired = day
    return TriggerState(text, trigger_words(text), fired, gap)


def watches(prices: PriceBook, pos: Position, session: date) -> list[tr.Watch]:
    """Every exit trigger of the position's decisions, as the near-trigger rule reads them."""
    last = pos.last_look.session
    out: list[tr.Watch] = []
    for d in pos.decisions:
        for text in d.exit_triggers:
            if parse_trigger(text) is None:
                continue
            out.append(
                tr.Watch(
                    words=trigger_words(text),
                    then=_gap(prices, pos.ticker, d, text, last),
                    since=tuple(
                        (day, _gap(prices, pos.ticker, d, text, day))
                        for day in prices.sessions(last, session)
                    ),
                )
            )
    return out


def daily_returns(
    prices: PriceBook, ticker: str, after: date, session: date, window: int
) -> list[tr.DailyReturn]:
    """Split-adjusted close-to-close returns through `session`, starting far enough back that
    the first session after `after` has `window` returns before it (when the build has them)."""
    calendar = prices.sessions(None, session)
    first = bisect.bisect_right(calendar, after)
    days = calendar[max(first - window - 1, 0) :]
    values = returns(prices, ticker, days)
    return [tr.DailyReturn(day, v) for day, v in zip(days[1:], values, strict=True)]


def drawdown_on(
    con: sqlite3.Connection, owner_id: str, fund_id: str, session: date
) -> tuple[float, date] | None:
    """The fund's drawdown at the latest processed session on or before `session`, and which."""
    row = con.execute(
        "SELECT drawdown, session FROM nav_snapshots WHERE owner_id = ? AND fund_id = ?"
        " AND session <= ? ORDER BY session DESC LIMIT 1",
        (owner_id, fund_id, session.isoformat()),
    ).fetchone()
    return None if row is None else (float(row[0]), date.fromisoformat(row[1]))


def benchmark_closes(prices: PriceBook, session: date) -> list[tuple[date, float]]:
    s = prices.series(prices.benchmark)
    return [(d, c) for d, c in zip(s.dates, s.closes, strict=True) if d <= session]


# --- A review's context ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Criterion:
    """One kill criterion of the last decision, with the id the review's answer names it by."""

    id: str
    trigger: TriggerState | None  # an exit trigger: code has evaluated it
    condition: str | None  # a filing condition: the analyst checks it against what is new


@dataclass(frozen=True)
class ReviewContext:
    """Everything one review reads beyond the digest and the book, and what code will hold its
    answer to."""

    position: Position
    session: date
    triggers: tuple[ReviewTrigger, ...]
    evidence: tuple[EvidenceItem, ...]  # new, and within the cap
    evidence_cut: int  # new items past the cap, not shown
    notes: tuple[str, ...]
    new_claims: frozenset[str]  # digest figures from a filing no look has read
    basis_triggers: tuple[TriggerState, ...]  # the last decision's exit triggers
    unevaluable: tuple[str, ...]  # exit triggers code can't evaluate
    criteria: tuple[Criterion, ...]
    fired: tuple[str, ...]  # exit triggers a close reached after the last answered look
    regime: tr.Regime
    windows: tr.RegimeWindows
    incomplete: frozenset[str] = frozenset()  # filing ids listed whose text isn't all shown

    @property
    def evidence_ids(self) -> frozenset[str]:
        return frozenset(i.id for i in self.evidence)

    @property
    def filings_shown(self) -> list[str]:
        """The filings this review is shown: what later reviews won't show again."""
        return sorted({filing_id(i.accession) for i in self.evidence})

    @property
    def to_check(self) -> tuple[str, ...]:
        """Ids of the kill criteria the analyst must check: the filing conditions."""
        return tuple(c.id for c in self.criteria if c.condition is not None)


_KINDS = list(EvidenceKind)


def _reading_order(i: EvidenceItem) -> tuple[date, str, int, int]:
    return (i.available_from, i.accession, _KINDS.index(i.kind), i.start or 0)


def new_items(
    items: Sequence[EvidenceItem], pos: Position, session: date, cap: int
) -> tuple[list[EvidenceItem], set[str]]:
    """(the evidence a review is shown, the accessions the cap left text out of).

    New: available from the session the position was decided on through this one, in a filing
    whose text no review has shown in full (`Position.closed_filings`), and not an item a
    review was already shown. Every such filing is listed whatever the cap; its text items fill
    what is left, the newest filings first, and what the cap leaves out is shown next time."""
    closed, seen = pos.closed_filings, pos.seen_items
    fresh = [
        i
        for i in items
        if pos.opened <= i.available_from <= session
        and filing_id(i.accession) not in closed
        and i.id not in seen
    ]
    filings = [i for i in fresh if i.kind is EvidenceKind.FILING]
    text = sorted(
        (i for i in fresh if i.kind is not EvidenceKind.FILING),
        key=lambda i: (-i.available_from.toordinal(), *_reading_order(i)[1:]),
    )
    room = max(cap - len(filings), 0)
    kept, cut = text[:room], text[room:]
    return sorted([*filings, *kept], key=_reading_order), {i.accession for i in cut}


def review_context(
    prices: PriceBook,
    pos: Position,
    session: date,
    *,
    triggers: Sequence[ReviewTrigger],
    digest: Digest,
    found: Evidence,
    th: tr.Thresholds,
) -> ReviewContext:
    """What one review reads and is held to, from the position, the build's prices, the digest
    as it stands and the evidence found. Reads no database and asks no model."""
    shown, cut = new_items(found.items, pos, session, th.max_evidence_items)
    notes = list(found.notes)
    listed = {i.accession for i in shown}
    incomplete = frozenset(filing_id(a) for a in (set(found.incomplete) & listed) | cut)
    seen = pos.seen_accessions
    if seen:
        new_claims = frozenset(
            f.key
            for f in digest.figures()
            if f.value is not None and f.accession is not None and f.accession not in seen
        )
    else:
        # Without a record of what the last look read, nothing can be shown to be newer.
        new_claims = frozenset[str]()
        notes.append("the earlier looks recorded no filings, so no claim counts as new")
    basis = pos.basis
    states: list[TriggerState] = []
    unevaluable: list[str] = []
    for text in basis.exit_triggers:
        state = trigger_state(prices, pos.ticker, basis, text, session)
        if state is None:
            unevaluable.append(text)
        else:
            states.append(state)
    criteria: list[Criterion] = []
    a = basis.analyst
    if a is not None:
        own = {t.kind: t.grammar() for t in a.exit_triggers}
        for n, k in enumerate(a.kill_criteria or [], start=1):
            if k.exit_trigger is not None:
                state = trigger_state(prices, pos.ticker, basis, own[k.exit_trigger], session)
                criteria.append(Criterion(f"K{n}", state, None))
            else:
                criteria.append(Criterion(f"K{n}", None, k.filing_condition))
    # Fired since the last answered look: one a review has already seen fired, and held
    # through, is not news to the next review (N4).
    read = pos.last_answered.session
    fired: list[str] = []
    for d in pos.decisions:
        for text in d.exit_triggers:
            state = trigger_state(prices, pos.ticker, d, text, session)
            if state is not None and state.fired is not None and state.fired > read:
                fired.append(text)
    for c in criteria:
        if c.trigger is not None and c.trigger.fired is not None and c.trigger.fired > read:
            fired.append(c.trigger.text)
    fired = list(dict.fromkeys(fired))
    return ReviewContext(
        position=pos,
        session=session,
        triggers=tuple(triggers),
        evidence=tuple(shown),
        evidence_cut=len(cut),
        notes=tuple(notes),
        incomplete=incomplete,
        new_claims=new_claims,
        basis_triggers=tuple(states),
        unevaluable=tuple(unevaluable),
        criteria=tuple(criteria),
        fired=tuple(fired),
        regime=tr.regime(benchmark_closes(prices, session), th.regime),
        windows=th.regime,
    )


# --- A review as a model reads it -----------------------------------------------------------------

EVIDENCE_KINDS = {
    EvidenceKind.FILING: "filing",
    EvidenceKind.PRESS_RELEASE: "press release headline",
    EvidenceKind.RISK_HEADING_ADDED: "risk heading added to the annual report",
    EvidenceKind.RISK_HEADING_REMOVED: "risk heading removed from the annual report",
    EvidenceKind.GUIDANCE: "outlook sentence from the press release",
}

PAST_CHOICES_NOTE = (
    "the probability, upside, downside, conviction and every threshold were the analyst's"
    " choices at that decision, not facts"
)


def evidence_view(i: EvidenceItem) -> dict[str, Any]:
    """An evidence item as a model reads it: its id, what it is, and its text word for word.
    Never a model's label: a label is a choice, the quote is the fact (decisions/WT-65.md)."""
    form = i.form + (f" ({', '.join(i.items)})" if i.items else "")
    out: dict[str, Any] = {
        "id": i.id,
        "kind": EVIDENCE_KINDS[i.kind],
        "form": form,
        "filed": i.filing_date.isoformat(),
        "available_from": i.available_from.isoformat(),
    }
    if i.text is not None:
        out["text"] = i.text
    if i.context is not None:
        out["table_context"] = i.context.text
    return out


def _trigger_view(s: TriggerState) -> dict[str, str]:
    if s.fired is not None:
        return {"trigger": s.words, "status": f"fired at the {s.fired} close"}
    out = {"trigger": s.words, "status": "has not fired"}
    if s.gap is not None:
        out["distance"] = f"{fmt.format_frac(s.gap)} of return from firing"
    return out


def last_decision_view(ctx: ReviewContext) -> dict[str, Any]:
    """The decision the position rests on, as structure: its choices, never its prose."""
    d, a = ctx.position.basis, ctx.position.basis.analyst
    out: dict[str, Any] = {
        "decided": d.session.isoformat(),
        "action": MISSING if a is None else a.action.value,
        "outcome": d.outcome,
        "size": MISSING if d.size is None else fmt.format_frac(d.size),
        "decided_by": "a person" if d.mode == "human" else d.actor,
        "filled": d.fill_session.isoformat(),
        "exit_triggers": [_trigger_view(s) for s in ctx.basis_triggers]
        + [{"trigger": t, "status": "not evaluable by code"} for t in ctx.unevaluable],
    }
    if a is None or a.p_thesis is None or a.upside is None or a.downside is None:
        out["probability_ranges_kill_criteria_and_key_unknowns"] = (
            f"{MISSING} (this decision was made before the fund recorded them)"
        )
        return out
    out["p_thesis"] = fmt.format_frac(a.p_thesis)
    out["upside"] = fmt.format_frac(a.upside)
    out["downside"] = fmt.format_frac(a.downside)
    out["review_horizon_days"] = a.review_horizon_days
    out["conviction"] = fmt.format_score(a.conviction)
    out["kill_criteria"] = [
        {"id": c.id, "filing_condition": c.condition, "checked_by": "you, against what is new"}
        if c.condition is not None
        else {"id": c.id, "checked_by": "code", **(_trigger_view(c.trigger) if c.trigger else {})}
        for c in ctx.criteria
    ]
    out["key_unknowns"] = [
        {"question": u.question, "resolved_by": u.resolved_by} for u in a.key_unknowns or []
    ]
    out["the_analysts_choices"] = PAST_CHOICES_NOTE
    return out


def position_view(ctx: ReviewContext, weight: float, prices: PriceBook) -> dict[str, Any]:
    first = ctx.position.decisions[0]
    r = return_since_fill(prices, ctx.position.ticker, first, ctx.session)
    return {
        "weight": fmt.format_frac(weight),
        "decided": first.session.isoformat(),
        "first_fill": first.fill_session.isoformat(),
        "return_since_first_fill": MISSING if r is None else fmt.format_frac(r[0]),
        "spy_return_same_sessions": MISSING if r is None or r[1] is None else fmt.format_frac(r[1]),
        "price_basis": "price return only",
    }


def regime_view(r: tr.Regime, w: tr.RegimeWindows, benchmark: str) -> dict[str, Any]:
    """The regime figures as a model reads them. Figures only: no word says what they mean."""
    trend: dict[str, Any] = {"average_over_sessions": w.trend_sessions}
    if r.trend_average is None or r.trend_gap is None:
        trend |= {"average_close": MISSING, "why": r.trend_reason}
    else:
        trend |= {
            "average_close": fmt.format_price(r.trend_average),
            "close_against_average": fmt.format_frac(r.trend_gap),
        }
    vol: dict[str, Any] = {"daily_returns": w.volatility_sessions}
    if r.volatility is None:
        vol |= {"annualised": MISSING, "why": r.volatility_reason}
    else:
        vol["annualised"] = fmt.format_frac(r.volatility)
        vol["past_readings"] = r.readings
        if r.percentile is None:
            vol |= {"share_of_past_readings_at_or_below": MISSING, "why": r.percentile_reason}
        else:
            vol["share_of_past_readings_at_or_below"] = fmt.format_frac(r.percentile)
            if r.percentile_reason is not None:
                vol["note"] = r.percentile_reason
    return {
        "benchmark": benchmark,
        "session": MISSING if r.session is None else r.session.isoformat(),
        "close": MISSING if r.close is None else fmt.format_price(r.close),
        "trend": trend,
        "realised_volatility": vol,
        "what_these_are": "figures about the market, not a verdict on it",
    }


def review_view(ctx: ReviewContext, weight: float, prices: PriceBook) -> dict[str, Any]:
    """The `review` block of a review's inputs: why now, the position, the last decision, what
    is new since the last look, and the regime figures."""
    look = ctx.position.last_answered
    new: dict[str, Any] = {"evidence": [evidence_view(i) for i in ctx.evidence]}
    if ctx.evidence_cut:
        new["evidence_not_shown"] = (
            f"text from {ctx.evidence_cut} of these filings is past this review's cap; the next"
            " review reads it"
        )
    new["claims"] = sorted(ctx.new_claims)
    if ctx.notes:
        new["notes"] = list(ctx.notes)
    return {
        "why_now": [t.detail for t in ctx.triggers],
        "last_look": {
            "session": look.session.isoformat(),
            "what": "a review" if look.review else "the decision that last traded the position",
        },
        "position": position_view(ctx, weight, prices),
        "last_decision": last_decision_view(ctx),
        "new_since_last_look": new,
        "regime": regime_view(ctx.regime, ctx.windows, prices.benchmark),
    }
