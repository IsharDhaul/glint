"""Nebula's chat (docs/nebula/CHAT.md): saved chats, messages and the events stream (WT-71).

- `POST /api/nebula/conversations` starts a chat with its first message, and
  `POST …/{id}/messages` adds one. Both answer at once (202) with the chat as it stands; the reply
  runs on the job runner. Follow it with the events stream or `GET …/{id}`. Sending a message is
  the only thing here that can call a model.
- `GET …/{id}/events` streams one server-sent event per stored item and one per status change. An
  answer is stored, and so sent, only after grounding (D21): nothing streams token by token.
- Deleting a chat needs `?confirm=<its exact title>` and hides it; nothing is erased.

Another owner's chat, and a deleted one, are 404 on every route.
"""

import sqlite3
import threading
from contextlib import closing
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Query, Request, Response
from fastapi.responses import StreamingResponse

from glint.api.build import Build
from glint.api.deps import Builds, CurrentBuild, response_build_id
from glint.api.errors import ApiError
from glint.api.owner import CurrentOwner, UserDb
from glint.contracts.api import ErrorCode
from glint.contracts.nebula import (
    ChatEvent,
    ChatMessageIn,
    ChatModelOption,
    ConversationItem,
    ConversationListResponse,
    ConversationRename,
    ConversationResponse,
    ConversationSummary,
    NebulaOptionsResponse,
)
from glint.core.paths import Paths
from glint.core.settings import get_settings
from glint.jobs.runner import JobOutput, runner_for
from glint.llm.client import Gateway
from glint.llm.config import GatewayConfig
from glint.llm.gateway import open_gateway
from glint.nebula import loop, store
from glint.nebula.events import stream
from glint.nebula.store import ConversationBusyError, Conversations
from glint.user.db import UserDatabase
from glint.user.repos import ConfirmationError, NotFoundError

router = APIRouter(tags=["nebula"])

JOB_KIND = "nebula_reply"


def make_gateway(user_db: UserDatabase) -> Gateway:
    """The gateway a reply uses (tests replace it)."""
    return open_gateway(get_settings(), user_db=user_db)


def model_available() -> bool:
    """Whether a reply can reach a model: a key, or recordings in replay (tests replace it)."""
    return GatewayConfig.resolve(get_settings()).model_available


_RECOVERED: set[Path] = set()
_RECOVERED_LOCK = threading.Lock()


def _recover(db: UserDatabase) -> None:
    """Once per process and user database: end the replies a stopped process left `working`
    (`loop.recover_interrupted`). A reload of the API mid-reply would otherwise leave a chat the
    page can't send to."""
    key = db.path.resolve()
    with _RECOVERED_LOCK:
        if key in _RECOVERED:
            return
        _RECOVERED.add(key)
    try:
        loop.recover_interrupted(db)
    except sqlite3.Error:
        with _RECOVERED_LOCK:
            _RECOVERED.discard(key)  # try again on the next request


def _chat(build: Build, db: UserDatabase, paths: Paths) -> loop.Chat:
    return loop.Chat(user_db=db, gateway=make_gateway(db), build=build, paths=paths)


def _missing(conversation_id: str) -> ApiError:
    return ApiError(404, ErrorCode.UNKNOWN_CONVERSATION, f"No chat with id {conversation_id}")


def _read(
    db: UserDatabase, owner_id: str, conversation_id: str
) -> tuple[ConversationSummary, list[ConversationItem]]:
    _recover(db)
    try:
        with closing(db.connect()) as con:
            chats = Conversations(con, owner_id)
            row = chats.get(conversation_id)
            items = [store.item(i) for i in chats.items(conversation_id)]
    except NotFoundError as exc:
        raise _missing(conversation_id) from exc
    return store.summary(row), items


def _response(
    request: Request, db: UserDatabase, owner_id: str, conversation_id: str
) -> ConversationResponse:
    conversation, items = _read(db, owner_id, conversation_id)
    return ConversationResponse(
        build_id=response_build_id(request), conversation=conversation, items=items
    )


def _run(chat: loop.Chat, conversation_id: str, turn_id: str) -> None:
    """Hand a taken message's reply to the job runner; if it can't be queued, end the reply."""

    def run() -> JobOutput:
        loop.reply(chat, conversation_id, turn_id)
        return JobOutput(ref_kind="conversation", ref_id=conversation_id)

    try:
        runner_for(chat.user_db).submit(
            JOB_KIND, run, ref_kind="conversation", ref_id=conversation_id
        )
    except Exception as exc:  # whatever stopped it, the message's reply must not stay claimed
        loop.abandon(chat, conversation_id, turn_id)
        raise ApiError(
            503, ErrorCode.USER_DB_UNAVAILABLE, f"the reply could not be started: {exc}"
        ) from exc


@router.get("/api/nebula/options")
def options(request: Request) -> NebulaOptionsResponse:
    """The composer's two pickers, from `chat` in config/llm.yaml. Needs no build and no key."""
    cfg = loop.chat_config()
    return NebulaOptionsResponse(
        build_id=response_build_id(request),
        models=[ChatModelOption(id=m.id, label=m.label) for m in cfg.models],
        efforts=list(cfg.efforts),
        default_model=cfg.default_model,
        default_effort=cfg.default_effort,
        max_message_chars=cfg.max_message_chars,
        model_available=model_available(),
    )


@router.get("/api/nebula/conversations")
def list_conversations(
    request: Request, owner: CurrentOwner, db: UserDb
) -> ConversationListResponse:
    _recover(db)
    with closing(db.connect()) as con:
        rows = Conversations(con, owner.id).all()
    return ConversationListResponse(
        build_id=response_build_id(request), conversations=[store.summary(r) for r in rows]
    )


@router.post("/api/nebula/conversations", status_code=202)
def start_conversation(
    request: Request,
    body: ChatMessageIn,
    *,
    build: CurrentBuild,
    builds: Builds,
    owner: CurrentOwner,
    db: UserDb,
) -> ConversationResponse:
    """Start a chat with its first message; the reply runs in the background. 422 for a message
    that is empty or too long, or a model or effort the chat doesn't offer."""
    chat = _chat(build, db, builds.paths)
    try:
        row, turn_id = loop.start(chat, body.text, body.model, body.effort)
    except loop.ChatError as exc:
        raise ApiError(422, ErrorCode.INVALID_REQUEST, exc.message, ["body", exc.where]) from exc
    _run(chat, row.id, turn_id)
    return _response(request, db, owner.id, row.id)


@router.get("/api/nebula/conversations/{conversation_id}")
def get_conversation(
    request: Request, conversation_id: str, owner: CurrentOwner, db: UserDb
) -> ConversationResponse:
    return _response(request, db, owner.id, conversation_id)


@router.patch("/api/nebula/conversations/{conversation_id}")
def rename_conversation(
    request: Request,
    conversation_id: str,
    body: ConversationRename,
    owner: CurrentOwner,
    db: UserDb,
) -> ConversationResponse:
    title = body.title.strip()
    if not title:
        raise ApiError(
            422, ErrorCode.INVALID_REQUEST, "title: 1 to 120 characters", ["body", "title"]
        )
    try:
        with closing(db.connect()) as con:
            Conversations(con, owner.id).rename(conversation_id, title)
    except NotFoundError as exc:
        raise _missing(conversation_id) from exc
    return _response(request, db, owner.id, conversation_id)


@router.delete("/api/nebula/conversations/{conversation_id}", status_code=204)
def delete_conversation(
    conversation_id: str,
    confirm: Annotated[str, Query(description="The chat's exact title")],
    owner: CurrentOwner,
    db: UserDb,
) -> Response:
    """Hide a chat (C7): it leaves the list and can't be opened; nothing is erased. 409 unless
    `confirm` is its exact title."""
    try:
        with closing(db.connect()) as con:
            Conversations(con, owner.id).delete(conversation_id, confirm)
    except NotFoundError as exc:
        raise _missing(conversation_id) from exc
    except ConfirmationError as exc:
        raise ApiError(409, ErrorCode.CONFIRMATION_REQUIRED, exc.message) from exc
    return Response(status_code=204)


@router.post("/api/nebula/conversations/{conversation_id}/messages", status_code=202)
def send_message(
    request: Request,
    conversation_id: str,
    body: ChatMessageIn,
    *,
    build: CurrentBuild,
    builds: Builds,
    owner: CurrentOwner,
    db: UserDb,
) -> ConversationResponse:
    """Add a message to a chat; the reply runs in the background. 409 while a reply is running."""
    _recover(db)
    chat = _chat(build, db, builds.paths)
    try:
        _, turn_id = loop.send(chat, conversation_id, body.text, body.model, body.effort)
    except NotFoundError as exc:
        raise _missing(conversation_id) from exc
    except ConversationBusyError as exc:
        raise ApiError(409, ErrorCode.CONVERSATION_BUSY, exc.message) from exc
    except loop.ChatError as exc:
        raise ApiError(422, ErrorCode.INVALID_REQUEST, exc.message, ["body", exc.where]) from exc
    _run(chat, conversation_id, turn_id)
    return _response(request, db, owner.id, conversation_id)


@router.get(
    "/api/nebula/conversations/{conversation_id}/events",
    response_class=StreamingResponse,
    responses={
        200: {
            "model": ChatEvent,
            "content": {"text/event-stream": {}},
            "description": "Server-sent events, one ChatEvent per stored item or status change",
        }
    },
)
def conversation_events(conversation_id: str, owner: CurrentOwner, db: UserDb) -> StreamingResponse:
    _read(db, owner.id, conversation_id)  # 404 before the stream starts
    return StreamingResponse(
        stream(lambda: _read(db, owner.id, conversation_id)),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
