"""`/api/fund…` (WT-26): the paper fund. 501 until WT-26. The mandate routes are WT-22's."""

from fastapi import APIRouter

from glint.api.errors import not_implemented
from glint.contracts.fund import (
    FundInitRequest,
    FundResponse,
    LedgerResponse,
    NavResponse,
    PositionsResponse,
)

router = APIRouter(tags=["fund"])


@router.get("/api/fund")
def get_fund() -> FundResponse:
    raise not_implemented("WT-26")


@router.post("/api/fund/init")
def init_fund(body: FundInitRequest) -> FundResponse:
    raise not_implemented("WT-26")


@router.get("/api/fund/positions")
def get_positions() -> PositionsResponse:
    raise not_implemented("WT-26")


@router.get("/api/fund/nav")
def get_nav() -> NavResponse:
    raise not_implemented("WT-26")


@router.get("/api/fund/ledger")
def get_ledger(tail: int | None = None) -> LedgerResponse:
    raise not_implemented("WT-26")
