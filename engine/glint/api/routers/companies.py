"""Stub routes returning 501 until WT-08 implements them: search, companies, history."""

from fastapi import APIRouter, Query

from glint.api.errors import not_implemented
from glint.contracts.api import CompanyResponse, HistoryResponse, SearchResponse

router = APIRouter(tags=["companies"])


@router.get("/api/search")
def search(q: str = Query(min_length=1)) -> SearchResponse:
    raise not_implemented("WT-08")


@router.get("/api/companies/{ticker}")
def company(
    ticker: str,
    screen: str | None = Query(default=None, description="lz-string compressed Screen JSON"),
) -> CompanyResponse:
    raise not_implemented("WT-08")


@router.get("/api/companies/{ticker}/history")
def history(ticker: str, metric: str) -> HistoryResponse:
    raise not_implemented("WT-08")
