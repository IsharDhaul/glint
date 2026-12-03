"""`/api/me…` (WT-12): owner, settings, dashboard layout. 501 until WT-12."""

from fastapi import APIRouter

from glint.api.errors import not_implemented
from glint.contracts.me import Layout, LayoutResponse, MeResponse, MeSettings, MeSettingsResponse

router = APIRouter(tags=["me"])


@router.get("/api/me")
def get_me() -> MeResponse:
    raise not_implemented("WT-12")


@router.get("/api/me/settings")
def get_settings() -> MeSettingsResponse:
    raise not_implemented("WT-12")


@router.put("/api/me/settings")
def put_settings(body: MeSettings) -> MeSettingsResponse:
    raise not_implemented("WT-12")


@router.get("/api/me/layout")
def get_layout() -> LayoutResponse:
    raise not_implemented("WT-12")


@router.put("/api/me/layout")
def put_layout(body: Layout) -> LayoutResponse:
    raise not_implemented("WT-12")
