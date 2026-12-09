"""Room events (WT-33 step 5): one server-sent event per finished turn, check or decision (D21).

Events are read from the debate's stored rows, not passed in memory, so a debate run by the API's
job runner, by `glint fund run` or by another process streams the same way. A turn is stored only
after grounding has passed or failed, so a turn event never carries text that could still fail
the check: a withheld turn's event has no output. Nothing streams token by token.

The stream polls the rows, sends each new item once in the order it was written, sends a
`status` event whenever the status changes, and ends when the debate is decided, blocked,
withheld or ended with no action (or after `timeout` seconds, so an abandoned connection
doesn't poll forever).
"""

import time
from collections.abc import Callable, Iterator

from glint.agents.store import DebateRecord
from glint.contracts.enums import DebateStatus
from glint.contracts.room import RoomEvent

FINAL = frozenset(
    {DebateStatus.DECIDED, DebateStatus.BLOCKED, DebateStatus.WITHHELD, DebateStatus.NO_ACTION}
)

POLL_SECONDS = 0.5
"""How often a stream re-reads the debate's rows. Plumbing, not a threshold."""

STREAM_TIMEOUT_SECONDS = 15 * 60
"""A stream ends after this long even if the debate hasn't (an abandoned tab). Plumbing."""


def timeline(record: DebateRecord) -> list[tuple[str, RoomEvent]]:
    """Every finished item of a debate as (key, event), in the order it was written."""
    pid = record.proposal.id
    items: list[tuple[float, int, str, RoomEvent]] = []
    for t in record.turns:
        ev = RoomEvent(kind="turn", debate_id=pid, turn=t.turn)
        items.append((t.turn.created_at.timestamp(), 0, f"turn:{t.turn.order}", ev))
    for c in record.checks:
        ev = RoomEvent(kind="check", debate_id=pid, check=c.check)
        items.append((c.created_at.timestamp(), 1, f"check:{c.id}", ev))
    if record.decision is not None:
        d = record.decision.decision
        ev = RoomEvent(kind="decision", debate_id=pid, decision=d)
        items.append((d.created_at.timestamp(), 2, "decision", ev))
    items.sort(key=lambda x: (x[0], x[1]))
    return [(key, ev) for _, _, key, ev in items]


def sse(event: RoomEvent) -> str:
    return f"event: {event.kind}\ndata: {event.model_dump_json()}\n\n"


def stream(
    read: Callable[[], DebateRecord],
    *,
    poll: float = POLL_SECONDS,
    timeout: float = STREAM_TIMEOUT_SECONDS,
    sleep: Callable[[float], None] = time.sleep,
    monotonic: Callable[[], float] = time.monotonic,
) -> Iterator[str]:
    """SSE text for one debate, from what is stored now until it ends."""
    sent: set[str] = set()
    last: DebateStatus | None = None
    deadline = monotonic() + timeout
    while True:
        record = read()
        for key, ev in timeline(record):
            if key not in sent:
                sent.add(key)
                yield sse(ev)
        status = record.status
        if status is not last:
            last = status
            yield sse(RoomEvent(kind="status", debate_id=record.proposal.id, status=status))
        if status in FINAL or monotonic() >= deadline:
            return
        sleep(poll)
