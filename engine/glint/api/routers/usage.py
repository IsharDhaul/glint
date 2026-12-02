"""`GET /api/usage` (WT-21): month-to-date model spend. 501 until WT-21."""

from fastapi import APIRouter

from glint.api.errors import not_implemented
from glint.contracts.llm import UsageResponse

router = APIRouter(tags=["llm"])


@router.get("/api/usage")
def get_usage() -> UsageResponse:
    raise not_implemented("WT-21")
