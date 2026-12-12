"""Chat events (docs/nebula/CHAT.md §3): one server-sent event per stored item, never a token.

The agent room's pattern (`glint.agents.events`): events are read from the chat's stored rows,
not passed in memory, so a reply run by the API's job runner or by `glint nebula ask` in another
process streams the same way. An answer is stored only after grounding, so no event carries text
that could still fail the check (C1, D21).

The stream polls the rows, sends each item once in `seq` order, sends a `status` event whenever
the status changes, and ends when the chat is idle (or after `timeout` seconds, so an abandoned
tab doesn't poll forever). A stream opened again sends every stored item again: the page keeps
the ones it already has, by id.
"""

import time
from collections.abc import Callable, Iterator

from glint.contracts.enums import ChatStatus
from glint.contracts.nebula import ChatEvent, ConversationItem, ConversationSummary

POLL_SECONDS = 0.25
"""How often a stream re-reads the chat's rows. Plumbing, not a threshold."""

STREAM_TIMEOUT_SECONDS = 15 * 60
"""A stream ends after this long even if the reply hasn't (an abandoned tab). Plumbing."""

Read = Callable[[], tuple[ConversationSummary, list[ConversationItem]]]


def sse(event: ChatEvent) -> str:
    return f"event: {event.kind}\ndata: {event.model_dump_json()}\n\n"


def stream(
    read: Read,
    *,
    poll: float = POLL_SECONDS,
    timeout: float = STREAM_TIMEOUT_SECONDS,
    sleep: Callable[[float], None] = time.sleep,
    monotonic: Callable[[], float] = time.monotonic,
) -> Iterator[str]:
    """SSE text for one chat, from what is stored now until its reply ends."""
    sent: set[str] = set()
    last: ChatStatus | None = None
    deadline = monotonic() + timeout
    while True:
        conversation, items = read()
        for item in items:
            if item.id not in sent:
                sent.add(item.id)
                yield sse(ChatEvent(kind="item", conversation_id=conversation.id, item=item))
        if conversation.status is not last:
            last = conversation.status
            yield sse(
                ChatEvent(
                    kind="status", conversation_id=conversation.id, status=conversation.status
                )
            )
        if conversation.status is ChatStatus.IDLE or monotonic() >= deadline:
            return
        sleep(poll)
