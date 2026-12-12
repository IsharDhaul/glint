"""Saved chats (docs/nebula/CHAT.md §3): `conversations` and insert-only `conversation_items`.

A `Conversations` repository is built for one owner and every statement filters by that owner's
id, in the style of `glint.user.repos`: another owner's chat reads exactly like a chat that does
not exist, and so does a deleted one. Deleting sets `deleted_at` (C7): the chat leaves the list
and can't be opened, and its items stay where they are. Items are only ever added, each with the
next `seq` of its chat, taken inside the write transaction so two writers never share one.

An item keeps two things: `payload_json`, what the page shows (`glint.contracts.nebula`), and
`api_json`, the message as the model API had it, which the loop replays unchanged as history.
"""

import sqlite3
from collections.abc import Callable
from datetime import datetime
from typing import Any

import orjson

from glint.contracts.enums import ChatEffort, ChatItemKind, ChatStatus
from glint.contracts.nebula import (
    ChatAnswer,
    ChatPlain,
    ChatToolCall,
    ChatToolResult,
    ChatUserMessage,
    ConversationItem,
    ConversationSummary,
)
from glint.contracts.user import ConversationItemRow, ConversationRow
from glint.core.errors import GlintError
from glint.user.db import new_id, now_utc
from glint.user.repos import ConfirmationError, NotFoundError, write

TITLE_MAX = 80
"""A title's length, as the page cuts it (`titleFrom` in web/src/lib/nebula/chat.ts). Plumbing."""

_TRAILING = " ,.;:–—-"
"""What a cut title must not end on, before its ellipsis. Stripped as characters, not by a
regular expression: the text is the person's own, and a pattern anchored at the end backtracks
on a long run of these (CodeQL py/polynomial-redos)."""


class ConversationBusyError(GlintError):
    """The chat already has a reply in progress: one reply at a time."""

    code = "CONVERSATION_BUSY"


def title_from(text: str, max_chars: int = TITLE_MAX) -> str:
    """A chat's title (C8): its first message on one line, cut at a word to `max_chars`. No model
    call for a label. The same rule as the page's `titleFrom`, so a title is one thing."""
    one = " ".join(text.split())
    if len(one) <= max_chars:
        return one
    cut = one[: max_chars - 1]
    at = cut.rfind(" ")
    head = cut[:at] if at > max_chars / 2 else cut
    return head.rstrip(_TRAILING) + "…"


def _dumps(value: Any) -> str:
    return orjson.dumps(value, option=orjson.OPT_SORT_KEYS).decode()


def _dumps_as_is(value: Any) -> str:
    """JSON in the order given. For `api_json`: a tool call's input goes back to the model in
    the key order the model wrote it, so a later reply's request matches the earlier one's
    byte for byte and reads the prompt cache instead of rewriting it."""
    return orjson.dumps(value).decode()


def _conversation(row: sqlite3.Row) -> ConversationRow:
    deleted = row["deleted_at"]
    return ConversationRow(
        id=row["id"],
        owner_id=row["owner_id"],
        title=row["title"],
        model=row["model"],
        effort=ChatEffort(row["effort"]),
        status=ChatStatus(row["status"]),
        created_at=datetime.fromisoformat(row["created_at"]),
        updated_at=datetime.fromisoformat(row["updated_at"]),
        deleted_at=datetime.fromisoformat(deleted) if deleted else None,
    )


def _item(row: sqlite3.Row) -> ConversationItemRow:
    return ConversationItemRow(
        id=row["id"],
        owner_id=row["owner_id"],
        conversation_id=row["conversation_id"],
        seq=row["seq"],
        turn_id=row["turn_id"],
        kind=ChatItemKind(row["kind"]),
        payload_json=orjson.loads(row["payload_json"]),
        api_json=orjson.loads(row["api_json"]) if row["api_json"] else None,
        llm_call_id=row["llm_call_id"],
        build_id=row["build_id"],
        model=row["model"],
        effort=ChatEffort(row["effort"]) if row["effort"] else None,
        cost_usd=row["cost_usd"],
        created_at=datetime.fromisoformat(row["created_at"]),
    )


Payload = ChatUserMessage | ChatToolCall | ChatToolResult | ChatAnswer | ChatPlain

_KIND: dict[type[Payload], ChatItemKind] = {
    ChatUserMessage: ChatItemKind.USER,
    ChatToolCall: ChatItemKind.TOOL_CALL,
    ChatToolResult: ChatItemKind.TOOL_RESULT,
    ChatAnswer: ChatItemKind.ANSWER,
    ChatPlain: ChatItemKind.PLAIN,
}
_PAYLOAD: dict[ChatItemKind, type[Payload]] = {kind: model for model, kind in _KIND.items()}


def summary(row: ConversationRow) -> ConversationSummary:
    return ConversationSummary(
        id=row.id,
        title=row.title,
        model=row.model,
        effort=row.effort,
        status=row.status,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def item(row: ConversationItemRow) -> ConversationItem:
    """A stored row as the page's item: its payload under the field `kind` names."""
    payload = _PAYLOAD[row.kind].model_validate(row.payload_json)
    return ConversationItem.model_validate(
        {
            "id": row.id,
            "seq": row.seq,
            "turn_id": row.turn_id,
            "kind": row.kind,
            "created_at": row.created_at,
            row.kind.value: payload,
            "model": row.model,
            "effort": row.effort,
            "cost_usd": row.cost_usd,
            "build_id": row.build_id,
        }
    )


class Conversations:
    """Create, list, read, rename, hide and add to one owner's chats."""

    def __init__(
        self,
        con: sqlite3.Connection,
        owner_id: str,
        *,
        make_id: Callable[[], str] = new_id,
        now: Callable[[], str] = now_utc,
    ) -> None:
        """`make_id` and `now` are where ids and stamps come from: the mock export passes
        deterministic ones, so the exported chats regenerate byte for byte."""
        self.con = con
        self.owner_id = owner_id
        self._id = make_id
        self._now = now

    # --- chats ------------------------------------------------------------------------------

    def all(self) -> list[ConversationRow]:
        """Newest first by last change; deleted chats are not listed."""
        rows = self.con.execute(
            "SELECT * FROM conversations WHERE owner_id = ? AND deleted_at IS NULL"
            " ORDER BY updated_at DESC, rowid DESC",
            (self.owner_id,),
        ).fetchall()
        return [_conversation(r) for r in rows]

    def get(self, conversation_id: str) -> ConversationRow:
        row = self.con.execute(
            "SELECT * FROM conversations WHERE id = ? AND owner_id = ? AND deleted_at IS NULL",
            (conversation_id, self.owner_id),
        ).fetchone()
        if row is None:
            raise NotFoundError("chat", conversation_id)
        return _conversation(row)

    def create(self, title: str, model: str, effort: ChatEffort) -> ConversationRow:
        now = self._now()
        conversation_id = self._id()
        with write(self.con):
            self.con.execute(
                "INSERT INTO conversations (id, owner_id, title, model, effort, status,"
                " created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    conversation_id,
                    self.owner_id,
                    title,
                    model,
                    effort.value,
                    ChatStatus.IDLE.value,
                    now,
                    now,
                ),
            )
        return self.get(conversation_id)

    def rename(self, conversation_id: str, title: str) -> ConversationRow:
        """A new title. It is a label, not a change to the chat, so `updated_at` (the list's
        order, the day it is filed under) stays."""
        with write(self.con):
            cur = self.con.execute(
                "UPDATE conversations SET title = ?"
                " WHERE id = ? AND owner_id = ? AND deleted_at IS NULL",
                (title, conversation_id, self.owner_id),
            )
        if cur.rowcount == 0:
            raise NotFoundError("chat", conversation_id)
        return self.get(conversation_id)

    def delete(self, conversation_id: str, confirm: str | None) -> None:
        """Hide a chat, only if `confirm` is its exact title. Nothing is erased (C7)."""
        original = self.get(conversation_id)
        if confirm != original.title:
            raise ConfirmationError(
                f"To delete the chat, confirm with its exact title ({original.title!r})"
            )
        with write(self.con):
            self.con.execute(
                "UPDATE conversations SET deleted_at = ?"
                " WHERE id = ? AND owner_id = ? AND deleted_at IS NULL",
                (self._now(), conversation_id, self.owner_id),
            )

    def begin_reply(self, conversation_id: str, model: str, effort: ChatEffort) -> ConversationRow:
        """Mark the chat as working on a reply, with the model and effort picked for it (they
        are what the next reply uses too). `ConversationBusyError` if one is already running:
        the check and the change are one statement, so two messages can't both start."""
        with write(self.con):
            cur = self.con.execute(
                "UPDATE conversations SET status = ?, model = ?, effort = ?, updated_at = ?"
                " WHERE id = ? AND owner_id = ? AND deleted_at IS NULL AND status = ?",
                (
                    ChatStatus.WORKING.value,
                    model,
                    effort.value,
                    self._now(),
                    conversation_id,
                    self.owner_id,
                    ChatStatus.IDLE.value,
                ),
            )
        if cur.rowcount == 0:
            self.get(conversation_id)  # NotFound for a missing chat; else it is busy
            raise ConversationBusyError("Nebula is still answering this chat's last message")
        return self.get(conversation_id)

    def end_reply(self, conversation_id: str) -> None:
        """The reply is over (answered or not): the chat takes messages again. A deleted chat
        is set idle too, so a reply that ends after its chat was hidden leaves nothing working."""
        with write(self.con):
            self.con.execute(
                "UPDATE conversations SET status = ?, updated_at = ? WHERE id = ? AND owner_id = ?",
                (ChatStatus.IDLE.value, self._now(), conversation_id, self.owner_id),
            )

    # --- items ------------------------------------------------------------------------------

    def items(self, conversation_id: str) -> list[ConversationItemRow]:
        self.get(conversation_id)
        return self._items(conversation_id)

    def _items(self, conversation_id: str) -> list[ConversationItemRow]:
        rows = self.con.execute(
            "SELECT * FROM conversation_items WHERE conversation_id = ? AND owner_id = ?"
            " ORDER BY seq",
            (conversation_id, self.owner_id),
        ).fetchall()
        return [_item(r) for r in rows]

    def append(
        self,
        conversation_id: str,
        turn_id: str,
        payload: Payload,
        *,
        api: dict[str, Any] | None = None,
        llm_call_id: str | None = None,
        build_id: str | None = None,
        model: str | None = None,
        effort: ChatEffort | None = None,
        cost_usd: float | None = None,
    ) -> ConversationItemRow:
        """Add one item with the chat's next `seq`. The chat must be this owner's; a reply that
        is still running may add to a chat that was hidden meanwhile (its items are kept)."""
        item_id = self._id()
        kind = _KIND[type(payload)]
        with write(self.con):
            owned = self.con.execute(
                "SELECT 1 FROM conversations WHERE id = ? AND owner_id = ?",
                (conversation_id, self.owner_id),
            ).fetchone()
            if owned is None:
                raise NotFoundError("chat", conversation_id)
            seq = self.con.execute(
                "SELECT COALESCE(MAX(seq), 0) + 1 FROM conversation_items"
                " WHERE conversation_id = ?",
                (conversation_id,),
            ).fetchone()[0]
            now = self._now()
            self.con.execute(
                "INSERT INTO conversation_items (id, owner_id, conversation_id, seq, turn_id,"
                " kind, payload_json, api_json, llm_call_id, build_id, model, effort, cost_usd,"
                " created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    item_id,
                    self.owner_id,
                    conversation_id,
                    seq,
                    turn_id,
                    kind.value,
                    _dumps(payload.model_dump(mode="json")),
                    None if api is None else _dumps_as_is(api),
                    llm_call_id,
                    build_id,
                    model,
                    effort.value if effort else None,
                    cost_usd,
                    now,
                ),
            )
            self.con.execute(
                "UPDATE conversations SET updated_at = ? WHERE id = ? AND owner_id = ?",
                (now, conversation_id, self.owner_id),
            )
        row = self.con.execute(
            "SELECT * FROM conversation_items WHERE id = ?", (item_id,)
        ).fetchone()
        return _item(row)
