from fastapi import APIRouter

from glint.api.build import current_build_id
from glint.contracts.api import HealthResponse

router = APIRouter(tags=["meta"])


@router.get("/api/health")
def health() -> HealthResponse:
    return HealthResponse(build_id=current_build_id())
