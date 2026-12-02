"""`/api/room…` (WT-33): the agent room. 501 until WT-33. The mode route is WT-35's."""

from fastapi import APIRouter
from fastapi.responses import StreamingResponse

from glint.api.errors import not_implemented
from glint.contracts.room import (
    DebateListResponse,
    DebateResponse,
    DecisionRequest,
    DecisionResponse,
    ProposalRequest,
    RoomEvent,
)

router = APIRouter(tags=["room"])


@router.post("/api/room/proposals", status_code=202)
def create_proposal(body: ProposalRequest) -> DebateResponse:
    raise not_implemented("WT-33")


@router.get("/api/room/debates")
def list_debates() -> DebateListResponse:
    raise not_implemented("WT-33")


@router.get("/api/room/debates/{debate_id}")
def get_debate(debate_id: str) -> DebateResponse:
    raise not_implemented("WT-33")


@router.get(
    "/api/room/debates/{debate_id}/events",
    response_class=StreamingResponse,
    responses={
        200: {
            "model": RoomEvent,
            "content": {"text/event-stream": {}},
            "description": "Server-sent events, one RoomEvent per finished turn (D21)",
        }
    },
)
def debate_events(debate_id: str) -> StreamingResponse:
    raise not_implemented("WT-33")


@router.post("/api/room/decisions/{debate_id}")
def decide(debate_id: str, body: DecisionRequest) -> DecisionResponse:
    raise not_implemented("WT-33")
