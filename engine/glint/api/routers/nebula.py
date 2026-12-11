"""Nebula's chat (docs/nebula/CHAT.md): saved chats, messages and the events stream. 501 until
WT-71.

- `POST /api/nebula/conversations` starts a chat with its first message, and
  `POST …/{id}/messages` adds one. Both answer at once (202) with the chat as it stands; the reply
  runs in the background. Follow it with the events stream or `GET …/{id}`. Sending a message is
  the only thing here that can call a model.
- `GET …/{id}/events` streams one server-sent event per stored item and one per status change. An
  answer is stored, and so sent, only after grounding (D21): nothing streams token by token.
- Deleting a chat needs `?confirm=<its exact title>` and hides it; nothing is erased.
"""

from typing import Annotated

from fastapi import APIRouter, Query, Response
from fastapi.responses import StreamingResponse

from glint.api.errors import not_implemented
from glint.contracts.nebula import (
    ChatEvent,
    ChatMessageIn,
    ConversationListResponse,
    ConversationRename,
    ConversationResponse,
    NebulaOptionsResponse,
)

router = APIRouter(tags=["nebula"])

WORKTREE = "WT-71"


@router.get("/api/nebula/options")
def options() -> NebulaOptionsResponse:
    raise not_implemented(WORKTREE)


@router.get("/api/nebula/conversations")
def list_conversations() -> ConversationListResponse:
    raise not_implemented(WORKTREE)


@router.post("/api/nebula/conversations", status_code=202)
def start_conversation(body: ChatMessageIn) -> ConversationResponse:
    raise not_implemented(WORKTREE)


@router.get("/api/nebula/conversations/{conversation_id}")
def get_conversation(conversation_id: str) -> ConversationResponse:
    raise not_implemented(WORKTREE)


@router.patch("/api/nebula/conversations/{conversation_id}")
def rename_conversation(conversation_id: str, body: ConversationRename) -> ConversationResponse:
    raise not_implemented(WORKTREE)


@router.delete("/api/nebula/conversations/{conversation_id}", status_code=204)
def delete_conversation(
    conversation_id: str,
    confirm: Annotated[str, Query(description="The chat's exact title")],
) -> Response:
    raise not_implemented(WORKTREE)


@router.post("/api/nebula/conversations/{conversation_id}/messages", status_code=202)
def send_message(conversation_id: str, body: ChatMessageIn) -> ConversationResponse:
    raise not_implemented(WORKTREE)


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
def conversation_events(conversation_id: str) -> StreamingResponse:
    raise not_implemented(WORKTREE)
