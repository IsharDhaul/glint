"""`/api/calls…` (WT-28): fictional calls and stress reads. 501 until WT-28."""

from fastapi import APIRouter

from glint.api.errors import not_implemented
from glint.contracts.calls import CallListResponse, CallResponse, StressResponse

router = APIRouter(tags=["calls"])


@router.get("/api/calls")
def list_calls() -> CallListResponse:
    raise not_implemented("WT-28")


@router.get("/api/calls/{call_id}")
def get_call(call_id: str) -> CallResponse:
    raise not_implemented("WT-28")


@router.get("/api/calls/{call_id}/stress")
def get_stress(call_id: str) -> StressResponse:
    raise not_implemented("WT-28")
