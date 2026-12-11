"""The spend ladder (WT-68): optional model work stops before the monthly cap is reached.

    step = ladder_step(month_usd, cfg)          # None, REDUCE or ESSENTIAL
    if not allows(Work.REVIEW, step): ...       # held back: write an event, show the plain view

Thresholds are `ladder.reduce_usd` and `ladder.essential_usd` in `config/llm.yaml` (principle 8).

- **reduce** (month to date at or above `reduce_usd`): a holding review runs only for a name with a
  trigger, and the weekly reflection is skipped.
- **essential** (at or above `essential_usd`): only work a person started runs, such as a debate
  started from the room page, a research report or a pitch.

The caps themselves ($100 a month, $1 a run) are unchanged and still enforced on every request; the
ladder only decides which work is asked for before them. Work a person started is never held back.
Each piece of work held back writes one insert-only `llm_ladder_events` row.
"""

import sqlite3
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from glint.contracts.enums import LadderStep
from glint.contracts.user import LlmLadderEventRow
from glint.llm.budget import iso, month_start


class Work(StrEnum):
    """What kind of work a model call is part of; it says where the ladder stops it."""

    REQUESTED = "requested"  # a person started it: always runs
    SCHEDULED = "scheduled"  # a nightly debate or label run: stops at essential
    REVIEW_TRIGGERED = "review_triggered"  # a holding review of a name with a trigger
    REVIEW = "review"  # a holding review with no trigger: stops at reduce
    REFLECTION = "reflection"  # the weekly reflection: stops at reduce


STOPS_AT: dict[Work, LadderStep] = {
    Work.SCHEDULED: LadderStep.ESSENTIAL,
    Work.REVIEW_TRIGGERED: LadderStep.ESSENTIAL,
    Work.REVIEW: LadderStep.REDUCE,
    Work.REFLECTION: LadderStep.REDUCE,
}
"""The first step at which each kind of work is held back. REQUESTED is never held back."""

_ORDER = {LadderStep.REDUCE: 1, LadderStep.ESSENTIAL: 2}


@dataclass(frozen=True)
class Thresholds:
    reduce_usd: float | None
    essential_usd: float | None


def ladder_step(month_usd: float, thresholds: Thresholds) -> LadderStep | None:
    """The step month-to-date spend has reached; None below every set threshold."""
    if thresholds.essential_usd is not None and month_usd >= thresholds.essential_usd:
        return LadderStep.ESSENTIAL
    if thresholds.reduce_usd is not None and month_usd >= thresholds.reduce_usd:
        return LadderStep.REDUCE
    return None


def threshold_for(step: LadderStep, thresholds: Thresholds) -> float:
    value = thresholds.reduce_usd if step is LadderStep.REDUCE else thresholds.essential_usd
    assert value is not None  # ladder_step only returns a step whose threshold is set
    return value


def allows(work: Work, step: LadderStep | None) -> bool:
    """Whether `work` runs at `step`."""
    stop = STOPS_AT.get(work)
    return step is None or stop is None or _ORDER[step] < _ORDER[stop]


@dataclass(frozen=True)
class Hold:
    """Work the ladder held back, with what it saw."""

    step: LadderStep
    month_usd: float
    threshold_usd: float
    message: str


def check(work: Work, month_usd: float, thresholds: Thresholds) -> Hold | None:
    """None if `work` runs; else why it is held back."""
    step = ladder_step(month_usd, thresholds)
    if allows(work, step):
        return None
    assert step is not None
    threshold = threshold_for(step, thresholds)
    message = (
        f"spend ladder: ${month_usd:.2f} spent this month, at or above the {step.value} step"
        f" (${threshold:.2f}); {work.value} work is held back"
    )
    return Hold(step, month_usd, threshold, message)


def record_hold(con: sqlite3.Connection, row: LlmLadderEventRow) -> None:
    con.execute(
        "INSERT INTO llm_ladder_events (id, owner_id, step, month, spent_usd, threshold_usd,"
        " purpose, run_id, ref_kind, ref_id, note, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            row.id,
            row.owner_id,
            row.step.value,
            row.month.isoformat(),
            row.spent_usd,
            row.threshold_usd,
            row.purpose,
            row.run_id,
            row.ref_kind,
            row.ref_id,
            row.note,
            iso(row.created_at),
        ),
    )


def holds_this_month(
    con: sqlite3.Connection, owner_id: str, now: datetime
) -> list[tuple[str, str | None, int]]:
    """(step, purpose, count) for this month's held-back work."""
    rows = con.execute(
        "SELECT step, purpose, COUNT(*) FROM llm_ladder_events WHERE owner_id = ? AND month = ?"
        " GROUP BY step, purpose ORDER BY step, purpose",
        (owner_id, month_start(now).date().isoformat()),
    ).fetchall()
    return [(str(s), p, int(n)) for s, p, n in rows]
