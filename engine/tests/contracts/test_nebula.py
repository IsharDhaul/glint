"""Nebula's chat contract (docs/nebula/CHAT.md): the item shapes and the plain-view reasons."""

from datetime import UTC, datetime
from typing import Any

import pytest
from pydantic import ValidationError

from glint.contracts.enums import ChatEffort, ChatItemKind, ChatPlainReason, ChatStatus
from glint.contracts.nebula import (
    ChatEvent,
    ChatMessageIn,
    ChatPlain,
    ChatUserMessage,
    ConversationItem,
)
from glint.contracts.user import INSERT_ONLY_TABLES, ROW_MODELS
from glint.llm.client import PlainReason

AT = datetime(2026, 12, 11, 15, 0, tzinfo=UTC)


def item(kind: ChatItemKind, **payload: Any) -> ConversationItem:
    return ConversationItem(id="i1", seq=1, turn_id="t1", kind=kind, created_at=AT, **payload)


def test_a_chat_can_show_every_reason_the_gateway_gives() -> None:
    # The spend ladder holds back optional work only; a chat is work a person started.
    gateway = {r.value for r in PlainReason} - {PlainReason.SPEND_LADDER.value}
    assert gateway <= {r.value for r in ChatPlainReason}


def test_efforts_are_anthropics_five_levels_lowest_first() -> None:
    assert [e.value for e in ChatEffort] == ["low", "medium", "high", "xhigh", "max"]


def test_an_item_carries_exactly_the_payload_its_kind_names() -> None:
    asked = ChatUserMessage(text="What protects Adobe's margin?")
    plain = ChatPlain(
        reason=ChatPlainReason.NO_API_KEY, message="No model key is set.", grounding=None
    )
    assert item(ChatItemKind.USER, user=asked).user == asked
    assert item(ChatItemKind.PLAIN, plain=plain).plain == plain
    with pytest.raises(ValidationError, match="exactly its own payload"):
        item(ChatItemKind.USER)  # no payload
    with pytest.raises(ValidationError, match="exactly its own payload"):
        item(ChatItemKind.ANSWER, user=asked)  # another kind's
    with pytest.raises(ValidationError, match="exactly its own payload"):
        item(ChatItemKind.USER, user=asked, plain=plain)  # two


def test_every_item_kind_has_a_payload_field() -> None:
    assert {k.value for k in ChatItemKind} <= set(ConversationItem.model_fields)


def test_a_message_needs_words_and_may_pick_a_model_and_effort() -> None:
    assert ChatMessageIn(text="hi").model is None
    assert ChatMessageIn(text="hi", effort="xhigh").effort is ChatEffort.XHIGH  # pyright: ignore[reportArgumentType]
    with pytest.raises(ValidationError):
        ChatMessageIn(text="")


def test_an_event_is_an_item_or_a_status() -> None:
    event = ChatEvent(kind="status", conversation_id="c1", status=ChatStatus.WORKING)
    assert event.item is None and event.status is ChatStatus.WORKING


def test_the_items_table_is_insert_only_and_the_chat_is_not() -> None:
    assert "conversation_items" in INSERT_ONLY_TABLES
    assert "conversations" not in INSERT_ONLY_TABLES  # renamed, and hidden with deleted_at
    assert "deleted_at" in ROW_MODELS["conversations"].model_fields
