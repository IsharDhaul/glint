"""The chat store on a temp user.sqlite: owner scoping, insert-only items, soft delete."""

import sqlite3
from collections.abc import Iterator
from contextlib import closing
from pathlib import Path

import pytest

from glint.contracts.enums import ChatEffort, ChatItemKind, ChatPlainReason, ChatStatus
from glint.contracts.nebula import ChatPlain, ChatToolCall, ChatUserMessage
from glint.nebula import store
from glint.nebula.store import ConversationBusyError, Conversations, title_from
from glint.user.db import UserDatabase, new_id, now_utc
from glint.user.repos import ConfirmationError, NotFoundError

MODEL = "claude-sonnet-5-5"


@pytest.fixture
def con(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    db = UserDatabase(tmp_path / "user.sqlite")
    with closing(db.connect()) as c:
        yield c


@pytest.fixture
def owner(con: sqlite3.Connection) -> str:
    return con.execute("SELECT id FROM owners WHERE is_local = 1").fetchone()[0]


@pytest.fixture
def other(con: sqlite3.Connection) -> str:
    oid = new_id()
    con.execute(
        "INSERT INTO owners (id, name, is_local, settings_json, created_at)"
        " VALUES (?, 'someone else', 0, '{}', ?)",
        (oid, now_utc()),
    )
    return oid


def test_a_title_is_the_first_message_cut_at_a_word() -> None:
    assert title_from("  What protects\nAdobe's   margin? ") == "What protects Adobe's margin?"
    long = "Compare the returns on capital of every software company in the build " * 3
    cut = title_from(long)
    assert len(cut) <= store.TITLE_MAX and cut.endswith("…") and not cut.endswith(" …")
    assert long.startswith(cut[:-1])
    # One long word has no place to cut: it is cut at the length.
    assert title_from("x" * 200) == "x" * (store.TITLE_MAX - 1) + "…"
    # The cut never leaves punctuation hanging before the ellipsis.
    assert title_from("a" * 70 + ", and then more words follow here") == "a" * 70 + ", and…"


def test_create_list_read_rename(con: sqlite3.Connection, owner: str) -> None:
    chats = Conversations(con, owner)
    a = chats.create("First", MODEL, ChatEffort.MEDIUM)
    b = chats.create("Second", "claude-opus-5-5", ChatEffort.HIGH)
    assert a.status is ChatStatus.IDLE and a.deleted_at is None and a.owner_id == owner
    assert [c.id for c in chats.all()] == [b.id, a.id]  # newest first
    renamed = chats.rename(a.id, "First, renamed")
    assert renamed.title == "First, renamed" and renamed.updated_at == a.updated_at
    assert [c.id for c in chats.all()] == [b.id, a.id]  # a rename does not reorder the list
    # A new item does: the chat it was added to comes first.
    chats.append(a.id, "t1", ChatUserMessage(text="hello"))
    assert [c.id for c in chats.all()] == [a.id, b.id]
    assert store.summary(chats.get(a.id)).title == "First, renamed"


def test_items_take_the_next_seq_and_come_back_as_the_page_reads_them(
    con: sqlite3.Connection, owner: str
) -> None:
    chats = Conversations(con, owner)
    a = chats.create("A", MODEL, ChatEffort.MEDIUM)
    b = chats.create("B", MODEL, ChatEffort.MEDIUM)
    api = {"role": "user", "content": [{"type": "text", "text": "q"}]}
    first = chats.append(a.id, "t1", ChatUserMessage(text="q"), api=api)
    call = ChatToolCall(call_id="c1", tool="build_meta", label="Reading the build", input={})
    second = chats.append(a.id, "t1", call)
    elsewhere = chats.append(b.id, "t9", ChatUserMessage(text="other chat"))
    plain = ChatPlain(reason=ChatPlainReason.TOOL_ROUNDS, message="Stopped.", grounding=None)
    third = chats.append(
        a.id, "t1", plain, build_id="b1", model=MODEL, effort=ChatEffort.MEDIUM, cost_usd=0.02
    )
    assert [first.seq, second.seq, third.seq, elsewhere.seq] == [1, 2, 3, 1]
    rows = chats.items(a.id)
    assert [r.kind for r in rows] == [
        ChatItemKind.USER,
        ChatItemKind.TOOL_CALL,
        ChatItemKind.PLAIN,
    ]
    assert rows[0].api_json == api and rows[2].api_json is None
    items = [store.item(r) for r in rows]
    assert items[0].user is not None and items[0].user.text == "q"
    assert items[1].tool_call == call and items[1].answer is None
    assert items[2].plain == plain
    assert (items[2].model, items[2].effort, items[2].cost_usd, items[2].build_id) == (
        MODEL,
        ChatEffort.MEDIUM,
        0.02,
        "b1",
    )
    assert items[0].model is None and items[0].cost_usd is None


def test_an_api_message_is_kept_in_the_key_order_it_came_in(
    con: sqlite3.Connection, owner: str
) -> None:
    chats = Conversations(con, owner)
    a = chats.create("A", MODEL, ChatEffort.MEDIUM)
    use = {
        "type": "tool_use",
        "id": "tu",
        "name": "prices",
        "input": {"ticker": "X", "b": 1, "a": 2},
    }
    call = ChatToolCall(call_id="tu", tool="prices", label="Reading", input={"ticker": "X"})
    row = chats.append(a.id, "t1", call, api={"role": "assistant", "content": [use]})
    assert row.api_json is not None
    block = row.api_json["content"][0]
    # The model's own order, so a later request sends the same bytes and reads the prompt cache.
    assert list(block) == ["type", "id", "name", "input"]
    assert list(block["input"]) == ["ticker", "b", "a"]


def test_items_are_insert_only(con: sqlite3.Connection, owner: str) -> None:
    chats = Conversations(con, owner)
    a = chats.create("A", MODEL, ChatEffort.MEDIUM)
    row = chats.append(a.id, "t1", ChatUserMessage(text="q"))
    with pytest.raises(sqlite3.DatabaseError, match="insert-only"):
        con.execute("UPDATE conversation_items SET payload_json = '{}' WHERE id = ?", (row.id,))
    with pytest.raises(sqlite3.DatabaseError, match="insert-only"):
        con.execute("DELETE FROM conversation_items WHERE id = ?", (row.id,))


def test_a_delete_needs_the_exact_title_hides_the_chat_and_erases_nothing(
    con: sqlite3.Connection, owner: str
) -> None:
    chats = Conversations(con, owner)
    a = chats.create("Adobe's margin", MODEL, ChatEffort.MEDIUM)
    chats.append(a.id, "t1", ChatUserMessage(text="q"))
    with pytest.raises(ConfirmationError):
        chats.delete(a.id, None)
    with pytest.raises(ConfirmationError):
        chats.delete(a.id, "adobe's margin")
    chats.delete(a.id, "Adobe's margin")
    assert chats.all() == []
    for read in (chats.get, chats.items):
        with pytest.raises(NotFoundError):
            read(a.id)
    with pytest.raises(NotFoundError):
        chats.rename(a.id, "again")
    with pytest.raises(NotFoundError):
        chats.delete(a.id, "Adobe's margin")
    kept = con.execute("SELECT deleted_at FROM conversations WHERE id = ?", (a.id,)).fetchone()
    assert kept["deleted_at"] is not None
    count = con.execute(
        "SELECT COUNT(*) FROM conversation_items WHERE conversation_id = ?", (a.id,)
    ).fetchone()[0]
    assert count == 1


def test_another_owners_chat_reads_as_missing(
    con: sqlite3.Connection, owner: str, other: str
) -> None:
    mine = Conversations(con, owner)
    theirs = Conversations(con, other)
    a = mine.create("Mine", MODEL, ChatEffort.MEDIUM)
    mine.append(a.id, "t1", ChatUserMessage(text="q"))
    assert theirs.all() == []
    for call in (
        lambda: theirs.get(a.id),
        lambda: theirs.items(a.id),
        lambda: theirs.rename(a.id, "Theirs"),
        lambda: theirs.delete(a.id, "Mine"),
        lambda: theirs.append(a.id, "t2", ChatUserMessage(text="intruding")),
        lambda: theirs.begin_reply(a.id, MODEL, ChatEffort.LOW),
    ):
        with pytest.raises(NotFoundError):
            call()
    assert mine.get(a.id).title == "Mine" and len(mine.items(a.id)) == 1


def test_one_reply_at_a_time_and_the_choice_is_kept(con: sqlite3.Connection, owner: str) -> None:
    chats = Conversations(con, owner)
    a = chats.create("A", MODEL, ChatEffort.MEDIUM)
    working = chats.begin_reply(a.id, "claude-opus-5-5", ChatEffort.XHIGH)
    assert working.status is ChatStatus.WORKING
    assert (working.model, working.effort) == ("claude-opus-5-5", ChatEffort.XHIGH)
    with pytest.raises(ConversationBusyError):
        chats.begin_reply(a.id, MODEL, ChatEffort.LOW)
    assert chats.get(a.id).model == "claude-opus-5-5"  # the refused message changed nothing
    chats.end_reply(a.id)
    assert chats.get(a.id).status is ChatStatus.IDLE
    assert chats.begin_reply(a.id, MODEL, ChatEffort.LOW).effort is ChatEffort.LOW


def test_a_reply_that_outlives_its_chat_still_stores_and_ends(
    con: sqlite3.Connection, owner: str
) -> None:
    chats = Conversations(con, owner)
    a = chats.create("A", MODEL, ChatEffort.MEDIUM)
    chats.begin_reply(a.id, MODEL, ChatEffort.MEDIUM)
    chats.delete(a.id, "A")
    row = chats.append(a.id, "t1", ChatUserMessage(text="kept"))
    assert row.seq == 1
    chats.end_reply(a.id)
    status = con.execute("SELECT status FROM conversations WHERE id = ?", (a.id,)).fetchone()[0]
    assert status == ChatStatus.IDLE.value
