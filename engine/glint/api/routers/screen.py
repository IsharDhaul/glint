"""Stub routes returning 501 until WT-08 implements them: screen, export, distribution."""

from fastapi import APIRouter
from fastapi.responses import Response

from glint.api.errors import not_implemented
from glint.contracts.api import DistributionResponse, ScreenResponse
from glint.contracts.enums import Sector
from glint.contracts.screen import Screen, Within

router = APIRouter(tags=["screen"])


@router.post("/api/screen")
def run_screen(screen: Screen) -> ScreenResponse:
    raise not_implemented("WT-08")


@router.post(
    "/api/screen/export",
    response_class=Response,
    responses={200: {"content": {"text/csv": {}}, "description": "CSV stream (§2.12)"}},
)
def export_screen(screen: Screen) -> Response:
    raise not_implemented("WT-08")


@router.get("/api/distribution")
def distribution(
    metric: str, within: Within = Within.UNIVERSE, sector: Sector | None = None
) -> DistributionResponse:
    raise not_implemented("WT-08")
