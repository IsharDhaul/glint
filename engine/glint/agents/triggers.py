"""When a holding is due for review, and the market figures a review shows (WT-66 steps 1, 2).

Pure: every function takes facts (dates, returns, closes, thresholds) and returns what follows
from them. `agents/runner.py` gathers the facts from the ledger, the book and the build's prices.

**The last look** at a holding is its latest review, or the decision that last traded it if that
is later (a holding never reviewed counts from its decision). A holding is due at a session when
any of these holds; every threshold is in config/agents.yaml `reviews` (principle 8):

| Trigger | Fires when |
|---|---|
| scheduled | the session is `every_days` calendar days or more after the last look |
| new_evidence | a filing is available by the session that no look at the holding has read |
| price_move | at a session after the last look, the close-to-close return was beyond |
| | `move_sigma` sample standard deviations of the `move_sessions` daily returns before it |
| exit_trigger_near | an exit trigger of the position came closer to firing than it was at the |
| | last look: within `trigger_near` of its threshold, or past it |
| brake_near | the fund's drawdown is closer to the mandate's brake than at the last look: |
| | within `brake_near` of it, or past it |

**The last two fire on a change, not on a state.** A trigger three points from firing stays
there for weeks; if being near were enough, the holding would be reviewed every session to hear
the same answer. So each has a level (far, near, past) and fires when the level since the last
look is above the level at it. The weekly schedule covers a state that persists.

**Never a guess.** A move that can't be judged (a missing close, fewer than `move_sessions`
returns before it, returns with no variation) doesn't fire, and is counted so the run can say so.

**The regime figures** are SPY against its average close over `trend_sessions`, and SPY's
realised volatility over `volatility_sessions` (the sample standard deviation of daily returns
× √252) as a percentile of the same reading at each of the last `volatility_history_sessions`
sessions. Figures, never a verdict: no word here says whether the market is calm or not.
"""

import math
import statistics
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

from glint.contracts.config import RegimeConfig, ReviewsConfig
from glint.contracts.enums import ReviewTriggerKind
from glint.contracts.room import ReviewTrigger
from glint.fund.risk import TRADING_DAYS_PER_YEAR
from glint.llm import format as fmt

# --- Thresholds ----------------------------------------------------------------------------------


@dataclass(frozen=True)
class RegimeWindows:
    trend_sessions: int
    volatility_sessions: int
    volatility_history_sessions: int
    volatility_min_history_sessions: int


@dataclass(frozen=True)
class Thresholds:
    """config/agents.yaml `reviews`, every value set."""

    every_days: int
    move_sigma: float
    move_sessions: int
    trigger_near: float
    brake_near: float
    max_per_session: int
    max_evidence_items: int
    regime: RegimeWindows


def _all_set(block: str, values: dict[str, object]) -> None:
    unset = sorted(name for name, value in values.items() if value is None)
    if unset:
        raise ValueError(
            f"{block} isn't set in config/agents.yaml: {', '.join(unset)} (principle 8)"
        )


def regime_windows(cfg: RegimeConfig) -> RegimeWindows:
    _all_set("reviews.regime", cfg.model_dump())
    w = RegimeWindows(**cfg.model_dump())
    if w.volatility_min_history_sessions > w.volatility_history_sessions:
        raise ValueError(
            "reviews.regime: volatility_min_history_sessions is above"
            " volatility_history_sessions in config/agents.yaml"
        )
    return w


def thresholds(cfg: ReviewsConfig) -> Thresholds:
    """The review thresholds, or an error naming every one that is still null."""
    values = cfg.model_dump(exclude={"regime"})
    _all_set("reviews", values)
    return Thresholds(**values, regime=regime_windows(cfg.regime))


# --- Levels: far, near, past ---------------------------------------------------------------------

FAR, NEAR, PAST = 0, 1, 2


def level(gap: float | None, near: float) -> int:
    """How close a threshold is. `gap` is the distance still to go (zero or below: reached); a
    gap that can't be computed is far, because nothing shows it near."""
    if gap is None or not math.isfinite(gap):
        return FAR
    if gap <= 0:
        return PAST
    return NEAR if gap <= near else FAR


# --- The triggers --------------------------------------------------------------------------------


def scheduled(
    last_look: date, session: date, every_days: int, *, reviewed: bool
) -> ReviewTrigger | None:
    age = (session - last_look).days
    if age < every_days:
        return None
    since = f"Last reviewed {last_look}" if reviewed else f"Not reviewed since {last_look}"
    return ReviewTrigger(
        kind=ReviewTriggerKind.SCHEDULED,
        detail=f"{since}, {age} days before {session}; a review is due every {every_days} days.",
    )


@dataclass(frozen=True)
class Filing:
    """One filing and the first session whose decisions may use it (WT-65's availability)."""

    id: str
    form: str
    items: tuple[str, ...]
    available_from: date

    def words(self) -> str:
        items = f" ({', '.join(self.items)})" if self.items else ""
        return f"{self.form}{items} available from {self.available_from}"


def new_filings(
    filings: Sequence[Filing], opened: date, session: date, seen: frozenset[str]
) -> list[Filing]:
    """Filings no look at the holding has read yet, oldest first: available from the session the
    position was decided on (`opened`) through this one, and not in `seen` (the filings earlier
    reviews were shown, and those whose figures a decision's digest already carried).

    By id, not by date: a filing can be available before the fund's SEC download holds it, and
    a date rule would then skip it for good. Availability is computed from the current build's
    calendar on every run and never stored (decisions/WT-65.md: it can move later)."""
    found = [f for f in filings if opened <= f.available_from <= session and f.id not in seen]
    return sorted(found, key=lambda f: (f.available_from, f.id))


def new_evidence(
    filings: Sequence[Filing], opened: date, session: date, seen: frozenset[str]
) -> ReviewTrigger | None:
    found = new_filings(filings, opened, session, seen)
    if not found:
        return None
    count = "1 filing" if len(found) == 1 else f"{len(found)} filings"
    return ReviewTrigger(
        kind=ReviewTriggerKind.NEW_EVIDENCE,
        detail=f"{count} not yet reviewed: {'; '.join(f.words() for f in found)}.",
    )


@dataclass(frozen=True)
class DailyReturn:
    """A close-to-close return at `session`; None when either close is missing."""

    session: date
    value: float | None


@dataclass(frozen=True)
class Move:
    trigger: ReviewTrigger | None
    unjudged: int  # sessions after the last look whose move couldn't be judged


def price_move(
    returns: Sequence[DailyReturn], last_look: date, session: date, sigma: float, window: int
) -> Move:
    """The largest move after the last look, in standard deviations of the `window` returns
    before it, if it is beyond `sigma`. `returns` is oldest first."""
    best: tuple[float, DailyReturn, float] | None = None
    unjudged = 0
    for i, r in enumerate(returns):
        if not last_look < r.session <= session:
            continue
        before = [b.value for b in returns[max(0, i - window) : i]]
        known = [b for b in before if b is not None]
        if r.value is None or len(before) < window or len(known) < window:
            unjudged += 1
            continue
        sd = statistics.stdev(known)
        if not sd > 0:
            unjudged += 1
            continue
        z = abs(r.value) / sd
        if z > sigma and (best is None or z > best[0]):
            best = (z, r, sd)
    if best is None:
        return Move(None, unjudged)
    z, r, sd = best
    assert r.value is not None
    return Move(
        ReviewTrigger(
            kind=ReviewTriggerKind.PRICE_MOVE,
            detail=(
                f"The close moved {fmt.format_frac(r.value)} on {r.session}:"
                f" {fmt.format_score(z)} standard deviations of the {window} daily returns"
                f" before it ({fmt.format_frac(sd)} a day), beyond {fmt.format_score(sigma)}."
            ),
        ),
        unjudged,
    )


@dataclass(frozen=True)
class Watch:
    """One exit trigger of the position: how far it was from firing at the last look, and at
    each session since. A gap is in fractions of return since the fill; zero or below: fired."""

    words: str  # "a stop-loss at −15.0% since the fill"
    then: float | None  # None: not filled yet at the last look, or no figure
    since: tuple[tuple[date, float | None], ...]


def exit_trigger_gap(
    kind: str, threshold: float, ret: float, spy_ret: float | None
) -> float | None:
    """The distance still to go before a trigger in WT-26's grammar fires (`fund/reviews.py`
    `fired`): at or below zero it has."""
    if kind == "stop_loss":
        return ret - threshold
    if kind == "take_profit":
        return threshold - ret
    if kind == "lag_spy":
        return None if spy_ret is None else (ret - spy_ret) - threshold
    return None


def exit_trigger_near(watches: Sequence[Watch], near: float) -> ReviewTrigger | None:
    """The first exit trigger that came closer to firing than it was at the last look."""
    for w in watches:
        gaps = [(g, d) for d, g in w.since if g is not None and math.isfinite(g)]
        if not gaps:
            continue
        # Past: the first close that reached it (the day `inputs.trigger_state` names too).
        # Near: the closest it came.
        reached = [(g, d) for g, d in gaps if g <= 0]
        gap, when = reached[0] if reached else min(gaps)
        now = level(gap, near)
        if now <= level(w.then, near):
            continue
        words = w.words[:1].upper() + w.words[1:]
        if now == PAST:
            detail = f"{words} fired at the {when} close."
        else:
            detail = (
                f"{words} was {fmt.format_frac(gap)} of return from firing at the {when}"
                f" close, within {fmt.format_frac(near)}."
            )
        return ReviewTrigger(kind=ReviewTriggerKind.EXIT_TRIGGER_NEAR, detail=detail)
    return None


def brake_near(
    drawdown: float, drawdown_then: float | None, brake: float, near: float
) -> ReviewTrigger | None:
    """`drawdown` and `brake` are fractions from the peak, at or below zero."""
    now = level(drawdown - brake, near)
    then = level(None if drawdown_then is None else drawdown_then - brake, near)
    if now <= then:
        return None
    where = (
        "at or past the drawdown brake"
        if now == PAST
        else f"within {fmt.format_frac(near)} of the drawdown brake"
    )
    return ReviewTrigger(
        kind=ReviewTriggerKind.BRAKE_NEAR,
        detail=(
            f"The fund is {fmt.format_frac(drawdown)} from its peak, {where}"
            f" ({fmt.format_frac(brake)})."
        ),
    )


# --- Which reviews run ----------------------------------------------------------------------------


@dataclass(frozen=True)
class Due:
    """A holding and why it is due. No trigger: it isn't due, and it costs nothing."""

    ticker: str
    cik: str
    weight: float
    last_look: date
    reviewed: bool  # False: never reviewed; the last look is the decision that traded it
    triggers: tuple[ReviewTrigger, ...]
    notes: tuple[str, ...] = ()

    @property
    def event(self) -> bool:
        """Due because something happened, not only because the week is up."""
        return any(t.kind is not ReviewTriggerKind.SCHEDULED for t in self.triggers)


def in_order(due: Sequence[Due]) -> list[Due]:
    """Holdings that are due: those where something happened first, larger positions first;
    then those due on the schedule alone, the longest unreviewed first."""
    found = [d for d in due if d.triggers]
    return sorted(
        found,
        key=lambda d: (
            (0, -d.weight, d.ticker) if d.event else (1, d.last_look.toordinal(), d.ticker)
        ),
    )


def within_cap(due: Sequence[Due], done: int, cap: int) -> tuple[list[Due], list[Due]]:
    """(the reviews this session runs, those left for the next), given `done` already run."""
    ordered = in_order(due)
    room = max(cap - done, 0)
    return ordered[:room], ordered[room:]


# --- The regime figures ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Regime:
    """SPY's trend and realised volatility at one session. A missing figure has its reason."""

    session: date | None
    close: float | None
    trend_average: float | None
    trend_gap: float | None  # close ÷ average − 1
    trend_reason: str | None
    volatility: float | None  # annualised
    volatility_reason: str | None
    percentile: float | None  # share of readings at or below this session's, 0 to 1
    readings: int  # how many sessions' readings the percentile is taken among
    percentile_reason: str | None


def _volatility(closes: Sequence[float], end: int, sessions: int) -> float | None:
    """Realised volatility at index `end`: the last `sessions` daily returns, annualised."""
    if end < sessions:
        return None
    rets = [closes[i] / closes[i - 1] - 1 for i in range(end - sessions + 1, end + 1)]
    return statistics.stdev(rets) * math.sqrt(TRADING_DAYS_PER_YEAR)


def regime(closes: Sequence[tuple[date, float]], w: RegimeWindows) -> Regime:
    """`closes`: the benchmark's closes through the session, oldest first."""
    if not closes:
        why = "the build has no benchmark closes"
        return Regime(None, None, None, None, why, None, why, None, 0, why)
    session, close = closes[-1]
    values = [c for _, c in closes]
    last = len(values) - 1

    average = gap = trend_reason = None
    if len(values) >= w.trend_sessions:
        average = statistics.fmean(values[-w.trend_sessions :])
        gap = close / average - 1
    else:
        trend_reason = (
            f"the build holds {len(values)} benchmark sessions; the average needs"
            f" {w.trend_sessions}"
        )

    vol = _volatility(values, last, w.volatility_sessions)
    vol_reason = percentile = pct_reason = None
    readings = 0
    if vol is None:
        vol_reason = pct_reason = (
            f"the build holds {len(values)} benchmark sessions; one reading needs"
            f" {w.volatility_sessions + 1}"
        )
    else:
        first = max(last - w.volatility_history_sessions + 1, 0)
        history = [
            v
            for v in (_volatility(values, i, w.volatility_sessions) for i in range(first, last + 1))
            if v is not None
        ]
        readings = len(history)
        if readings < w.volatility_min_history_sessions:
            pct_reason = (
                f"the build holds {readings} sessions' readings; a percentile needs at least"
                f" {w.volatility_min_history_sessions}"
            )
        else:
            percentile = sum(1 for v in history if v <= vol) / readings
            if readings < w.volatility_history_sessions:
                pct_reason = (
                    f"taken among the {readings} sessions' readings the build holds, not the"
                    f" {w.volatility_history_sessions} asked for"
                )
    return Regime(
        session=session,
        close=close,
        trend_average=average,
        trend_gap=gap,
        trend_reason=trend_reason,
        volatility=vol,
        volatility_reason=vol_reason,
        percentile=percentile,
        readings=readings,
        percentile_reason=pct_reason,
    )
