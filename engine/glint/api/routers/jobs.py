"""`GET /api/jobs/{id}` (WT-21): background job status. 501 until WT-21."""

from fastapi import APIRouter

from glint.api.errors import not_implemented
from glint.contracts.llm import JobResponse

router = APIRouter(tags=["llm"])


@router.get("/api/jobs/{job_id}")
def get_job(job_id: str) -> JobResponse:
    raise not_implemented("WT-21")
