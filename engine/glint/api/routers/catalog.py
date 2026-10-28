"""Stub routes returning 501 until WT-08 implements them: metrics, sectors, presets."""

from fastapi import APIRouter

from glint.api.errors import not_implemented
from glint.contracts.api import MetricsResponse, PresetListResponse, PresetResponse, SectorsResponse

router = APIRouter(tags=["catalog"])


@router.get("/api/metrics")
def metrics() -> MetricsResponse:
    raise not_implemented("WT-08")


@router.get("/api/sectors")
def sectors() -> SectorsResponse:
    raise not_implemented("WT-08")


@router.get("/api/presets")
def presets() -> PresetListResponse:
    raise not_implemented("WT-08")


@router.get("/api/presets/{preset_id}")
def preset(preset_id: str) -> PresetResponse:
    raise not_implemented("WT-08")
