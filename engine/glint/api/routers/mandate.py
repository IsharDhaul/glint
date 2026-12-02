"""`/api/fund/mandate` (WT-22): the mandate, versioned per fund. 501 until WT-22."""

from fastapi import APIRouter

from glint.api.errors import not_implemented
from glint.contracts.fund import MandateLimits, MandateResponse

router = APIRouter(tags=["fund"])


@router.get("/api/fund/mandate")
def get_mandate() -> MandateResponse:
    raise not_implemented("WT-22")


@router.put("/api/fund/mandate")
def put_mandate(body: MandateLimits) -> MandateResponse:
    """A change is a new version; nothing is edited in place."""
    raise not_implemented("WT-22")
