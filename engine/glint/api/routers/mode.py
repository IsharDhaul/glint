"""`PUT /api/room/mode` (WT-35): human or autonomous, behind the gate (D8). 501 until WT-35."""

from fastapi import APIRouter

from glint.api.errors import not_implemented
from glint.contracts.room import ModeRequest, ModeResponse

router = APIRouter(tags=["room"])


@router.put("/api/room/mode")
def put_mode(body: ModeRequest) -> ModeResponse:
    raise not_implemented("WT-35")
