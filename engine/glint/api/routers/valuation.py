"""`/api/valuation/{ticker}/…` (WT-25): comps and DCF. 501 until WT-25."""

from fastapi import APIRouter

from glint.api.errors import not_implemented
from glint.contracts.valuation import CompsResponse, DcfRequest, DcfResponse

router = APIRouter(tags=["valuation"])


@router.get("/api/valuation/{ticker}/comps")
def get_comps(ticker: str) -> CompsResponse:
    raise not_implemented("WT-25")


@router.post("/api/valuation/{ticker}/dcf")
def post_dcf(ticker: str, body: DcfRequest) -> DcfResponse:
    raise not_implemented("WT-25")
