# Starlette's TestClient is untyped without the optional httpx2 package.
# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false
"""`/api/nebula/*` over the synthetic world with a scripted model: every route, a chat that is
another owner's, and the events stream."""

import threading
from collections.abc import Iterator
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from glint.api.app import create_app
from glint.api.build import BuildManager
from glint.api.routers import nebula as routes
from glint.contracts.db import DB_SCHEMA_VERSION, CurrentPointer
from glint.contracts.enums import ChatEffort
from glint.contracts.nebula import ChatEvent, ChatUserMessage
from glint.core.paths import Paths
from glint.llm.client import Gateway
from glint.llm.transport import BlockResponse, Request
from glint.nebula.store import Conversations
from glint.nebula.world import SYNTHETIC_DB, World
from glint.user.db import UserDatabase, new_id, now_utc
from tests.nebula.conftest import Scripted, answers, calls, gateway_config

URL = "/api/nebula/conversations"
Q = {"text": "What does the build hold?", "model": None, "effort": None}


class Model(Scripted):
    """A scripted model that can be held mid-round, so a test can act while a reply runs."""

    def __init__(self, rounds: list[BlockResponse]) -> None:
        super().__init__(rounds)
        self.hold: threading.Event | None = None

    def send_blocks(self, request: Request) -> BlockResponse:
        if self.hold is not None:
            assert self.hold.wait(timeout=10)
        return super().send_blocks(request)


@pytest.fixture
def model() -> Model:
    return Model([])


@pytest.fixture
def client(
    synthetic: World, tmp_path: Path, model: Model, monkeypatch: pytest.MonkeyPatch
) -> Iterator[TestClient]:
    folder = synthetic.build.path.parent
    pointer = CurrentPointer(
        build_id="synthetic",
        path=SYNTHETIC_DB,
        db_schema_version=DB_SCHEMA_VERSION,
        synthetic=True,
        created_at=datetime(2026, 1, 2, tzinfo=UTC),
    )
    (folder / "current.json").write_text(pointer.model_dump_json())
    cfg = gateway_config(tmp_path)

    def make_gateway(db: UserDatabase) -> Gateway:
        return Gateway(cfg, model, db)

    monkeypatch.setattr(routes, "make_gateway", make_gateway)
    monkeypatch.setattr(routes, "model_available", lambda: True)
    manager = BuildManager(Paths(raw_dir=folder / "raw", db_dir=folder))
    with TestClient(create_app(manager, user_db=synthetic.user_db)) as c:
        yield c


def events(client: TestClient, conversation_id: str) -> list[ChatEvent]:
    """The whole stream for a chat: it ends when the reply does."""
    r = client.get(f"{URL}/{conversation_id}/events")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/event-stream")
    out: list[ChatEvent] = []
    for chunk in r.text.strip().split("\n\n"):
        name, data = chunk.split("\n", 1)
        event = ChatEvent.model_validate_json(data.removeprefix("data: "))
        assert name == f"event: {event.kind}"
        out.append(event)
    return out


def test_options_are_the_config_s(client: TestClient) -> None:
    body = client.get("/api/nebula/options").json()
    assert [m["label"] for m in body["models"]] == ["Haiku 5.5", "Sonnet 5.5", "Opus 5.5"]
    assert body["efforts"] == ["low", "medium", "high", "xhigh", "max"]
    assert (body["default_model"], body["default_effort"]) == ("claude-sonnet-5-5", "medium")
    assert body["max_message_chars"] == 8000 and body["model_available"] is True


def test_a_message_starts_a_chat_and_the_stream_sends_each_item_once(
    client: TestClient, model: Model
) -> None:
    model.rounds = [calls(("tu_1", "build_meta", {})), answers("It holds synthetic companies.")]
    model.hold = threading.Event()
    started = client.post(URL, json=Q)
    assert started.status_code == 202
    body = started.json()
    cid = body["conversation"]["id"]
    assert body["conversation"]["status"] == "working" and body["build_id"] == "synthetic"
    assert body["conversation"]["title"] == Q["text"]
    assert [i["kind"] for i in body["items"]] == ["user"]
    # One reply at a time.
    busy = client.post(f"{URL}/{cid}/messages", json=Q)
    assert busy.status_code == 409 and busy.json()["error"] == "CONVERSATION_BUSY"
    model.hold.set()

    got = events(client, cid)
    items = [e.item for e in got if e.kind == "item" and e.item is not None]
    assert [i.kind.value for i in items] == ["user", "tool_call", "tool_result", "answer"]
    assert len({i.id for i in items}) == 4 and [i.seq for i in items] == [1, 2, 3, 4]
    statuses = [e.status.value for e in got if e.kind == "status" and e.status is not None]
    assert statuses[-1] == "idle" and got[-1].kind == "status"
    assert all(e.conversation_id == cid for e in got)
    # A stream opened again sends every stored item again, with the same ids, and ends.
    again = [e.item.id for e in events(client, cid) if e.item is not None]
    assert again == [i.id for i in items]

    read = client.get(f"{URL}/{cid}").json()
    assert read["conversation"]["status"] == "idle"
    assert [i["id"] for i in read["items"]] == again
    end = read["items"][-1]
    assert end["answer"]["text"] == "It holds synthetic companies."
    assert end["model"] == "claude-sonnet-5-5" and end["effort"] == "medium"
    assert end["build_id"] == "synthetic" and end["cost_usd"] > 0
    listed = client.get(URL).json()["conversations"]
    assert [c["id"] for c in listed] == [cid]

    # The chat goes on, with the pick kept for the next reply.
    model.rounds = [answers("Nothing more.")]
    pick = {"text": "Anything else?", "model": "claude-haiku-5-5", "effort": "low"}
    more = client.post(f"{URL}/{cid}/messages", json=pick)
    assert more.status_code == 202 and more.json()["conversation"]["model"] == "claude-haiku-5-5"
    events(client, cid)
    kinds = [i["kind"] for i in client.get(f"{URL}/{cid}").json()["items"]]
    assert kinds == ["user", "tool_call", "tool_result", "answer", "user", "answer"]


def test_a_message_is_checked(client: TestClient) -> None:
    for body, field in [
        ({"text": "", "model": None, "effort": None}, "text"),
        ({"text": "   ", "model": None, "effort": None}, "text"),
        ({"text": "x" * 8001, "model": None, "effort": None}, "text"),
        ({"text": "q", "model": "gpt-9", "effort": None}, "model"),
        ({"text": "q", "model": None, "effort": "extreme"}, "effort"),
    ]:
        r = client.post(URL, json=body)
        assert r.status_code == 422 and r.json()["error"] == "INVALID_REQUEST", body
        assert r.json()["path"][-1] == field
    assert client.get(URL).json()["conversations"] == []


def test_rename_and_delete(client: TestClient, model: Model, synthetic: World) -> None:
    model.rounds = [answers("A company.")]
    cid = client.post(URL, json=Q).json()["conversation"]["id"]
    events(client, cid)
    renamed = client.patch(f"{URL}/{cid}", json={"title": "  Build facts  "})
    assert renamed.status_code == 200 and renamed.json()["conversation"]["title"] == "Build facts"
    assert client.patch(f"{URL}/{cid}", json={"title": ""}).status_code == 422
    assert client.patch(f"{URL}/{cid}", json={"title": "   "}).status_code == 422
    assert client.delete(f"{URL}/{cid}").status_code == 422  # confirm is required
    wrong = client.delete(f"{URL}/{cid}", params={"confirm": "build facts"})
    assert wrong.status_code == 409 and wrong.json()["error"] == "CONFIRMATION_REQUIRED"
    assert client.delete(f"{URL}/{cid}", params={"confirm": "Build facts"}).status_code == 204
    assert client.get(URL).json()["conversations"] == []
    assert client.get(f"{URL}/{cid}").status_code == 404
    # Hidden, not erased (C7).
    with closing(synthetic.user_db.connect()) as con:
        kept = con.execute(
            "SELECT COUNT(*) FROM conversation_items WHERE conversation_id = ?", (cid,)
        ).fetchone()[0]
    assert kept == 2


def other_owners_chat(db: UserDatabase) -> str:
    with closing(db.connect()) as con:
        owner = new_id()
        con.execute(
            "INSERT INTO owners (id, name, is_local, settings_json, created_at)"
            " VALUES (?, 'someone else', 0, '{}', ?)",
            (owner, now_utc()),
        )
        return Conversations(con, owner).create("Theirs", "claude-sonnet-5-5", ChatEffort.LOW).id


@pytest.mark.parametrize("which", ["unknown", "another owner's"])
def test_a_chat_that_is_not_yours_is_missing_on_every_route(
    client: TestClient, synthetic: World, which: str
) -> None:
    cid = "nope" if which == "unknown" else other_owners_chat(synthetic.user_db)
    requests: list[tuple[str, str, dict[str, Any]]] = [
        ("GET", f"{URL}/{cid}", {}),
        ("PATCH", f"{URL}/{cid}", {"json": {"title": "Mine now"}}),
        ("DELETE", f"{URL}/{cid}", {"params": {"confirm": "Theirs"}}),
        ("POST", f"{URL}/{cid}/messages", {"json": Q}),
        ("GET", f"{URL}/{cid}/events", {}),
    ]
    for method, url, kwargs in requests:
        r = client.request(method, url, **kwargs)
        assert r.status_code == 404, (method, url, r.text)
        assert r.json()["error"] == "UNKNOWN_CONVERSATION"
    assert client.get(URL).json()["conversations"] == []


def test_without_a_build_the_pickers_and_the_list_still_answer(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(routes, "model_available", lambda: False)
    manager = BuildManager(Paths(raw_dir=tmp_path / "raw", db_dir=tmp_path / "data"))
    with TestClient(create_app(manager, user_db=UserDatabase(tmp_path / "user.sqlite"))) as c:
        assert c.get("/api/nebula/options").json()["model_available"] is False
        assert c.get(URL).json()["conversations"] == []
        r = c.post(URL, json=Q)
        assert r.status_code == 503 and r.json()["error"] == "NO_BUILD"
        assert c.get(URL).json()["conversations"] == []


def test_a_chat_left_working_by_a_stopped_process_is_ended_when_the_chats_are_next_read(
    client: TestClient, synthetic: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = synthetic.user_db.ensure().id
    with closing(synthetic.user_db.connect()) as con:
        chats = Conversations(con, owner)
        stuck = chats.create("Cut off", "claude-sonnet-5-5", ChatEffort.MEDIUM)
        chats.begin_reply(stuck.id, stuck.model, stuck.effort)
        chats.append(stuck.id, "t1", ChatUserMessage(text="q"))
    monkeypatch.setattr(routes, "_RECOVERED", set[Path]())
    listed = client.get(URL).json()["conversations"]
    assert [(c["id"], c["status"]) for c in listed] == [(stuck.id, "idle")]
    read = client.get(f"{URL}/{stuck.id}").json()
    assert [i["kind"] for i in read["items"]] == ["user", "plain"]
    assert read["items"][-1]["plain"]["reason"] == "model_error"
    # The stream of an idle chat sends what is stored and ends.
    assert [e.kind for e in events(client, stuck.id)] == ["item", "item", "status"]


def test_a_reply_that_cannot_be_queued_is_ended_and_the_chat_takes_messages_again(
    client: TestClient, model: Model, monkeypatch: pytest.MonkeyPatch
) -> None:
    real = routes.runner_for

    def no_runner(_db: UserDatabase) -> Any:
        raise RuntimeError("no worker")

    monkeypatch.setattr(routes, "runner_for", no_runner)
    refused = client.post(URL, json=Q)
    assert refused.status_code == 503
    (chat,) = client.get(URL).json()["conversations"]
    assert chat["status"] == "idle"
    kinds = [i["kind"] for i in client.get(f"{URL}/{chat['id']}").json()["items"]]
    assert kinds == ["user", "plain"]
    monkeypatch.setattr(routes, "runner_for", real)
    model.rounds = [answers("Here now.")]
    assert client.post(f"{URL}/{chat['id']}/messages", json=Q).status_code == 202
    events(client, chat["id"])
    assert client.get(f"{URL}/{chat['id']}").json()["items"][-1]["kind"] == "answer"


def test_a_plain_view_ends_the_stream_too(client: TestClient, model: Model) -> None:
    model.rounds = [answers("Its margin is 99.9%."), answers("Its margin is 99.9%.")]
    cid = client.post(URL, json=Q).json()["conversation"]["id"]
    got = events(client, cid)
    last = [e.item for e in got if e.item is not None][-1]
    assert last.plain is not None and last.plain.reason.value == "grounding_failed"
    assert last.plain.grounding is not None and last.plain.grounding.attempts == 2
    assert got[-1].kind == "status" and got[-1].status is not None
    assert got[-1].status.value == "idle"
