"""`/api/research…` (WT-29): reports. 501 until WT-29."""

from fastapi import APIRouter

from glint.api.errors import not_implemented
from glint.contracts.research import ResearchJobResponse, ResearchRequest, ResearchResponse

router = APIRouter(tags=["research"])


@router.get("/api/research/reports/{report_id}")
def get_report(report_id: str) -> ResearchResponse:
    raise not_implemented("WT-29")


@router.get("/api/research/{ticker}")
def get_latest_report(ticker: str) -> ResearchResponse:
    raise not_implemented("WT-29")


@router.post("/api/research/{ticker}", status_code=202)
def generate_report(ticker: str, body: ResearchRequest) -> ResearchJobResponse:
    raise not_implemented("WT-29")
