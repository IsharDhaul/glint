"""`GET /api/prices/{ticker}` (WT-20): daily bars and splits from the build. 501 until WT-20."""

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Query

from glint.api.errors import not_implemented
from glint.contracts.prices import PricesResponse

router = APIRouter(tags=["prices"])


@router.get("/api/prices/{ticker}")
def get_prices(
    ticker: str,
    from_: Annotated[date | None, Query(alias="from")] = None,
    to: date | None = None,
) -> PricesResponse:
    raise not_implemented("WT-20")
