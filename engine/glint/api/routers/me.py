"""`/api/me…` (WT-12): the owner, their settings (theme) and dashboard layouts.

One local owner and no login until Glint is shared (D4): `CurrentOwner` is that owner, and a
multi-user Glint changes only `glint.api.owner`. Settings live in `owners.settings_json`;
layouts in `layouts`, one per owner and page.
"""

from contextlib import closing
from typing import Annotated, Any

from fastapi import APIRouter, Query, Request

from glint.api.deps import response_build_id
from glint.api.errors import ApiError
from glint.api.owner import CurrentOwner, UserDb
from glint.contracts.api import ErrorCode
from glint.contracts.me import (
    Layout,
    LayoutResponse,
    MeResponse,
    MeSettings,
    MeSettingsResponse,
    Owner,
)
from glint.user.repos import Layouts, OwnerSettings

router = APIRouter(tags=["me"])

GRID_COLUMNS = 12  # the dashboard grid (contracts/me.py LayoutPanel)


def _settings(stored: dict[str, Any]) -> MeSettings:
    """Known keys only: a key a later version writes doesn't break an older reader."""
    return MeSettings.model_validate(
        {k: v for k, v in stored.items() if k in MeSettings.model_fields}
    )


@router.get("/api/me")
def get_me(request: Request, owner: CurrentOwner) -> MeResponse:
    return MeResponse(
        build_id=response_build_id(request),
        owner=Owner(
            id=owner.id, name=owner.name, is_local=owner.is_local, created_at=owner.created_at
        ),
    )


@router.get("/api/me/settings")
def get_settings(request: Request, db: UserDb, owner: CurrentOwner) -> MeSettingsResponse:
    with closing(db.connect()) as con:
        stored = OwnerSettings(con, owner.id).get()
    return MeSettingsResponse(build_id=response_build_id(request), settings=_settings(stored))


@router.put("/api/me/settings")
def put_settings(
    request: Request, body: MeSettings, db: UserDb, owner: CurrentOwner
) -> MeSettingsResponse:
    with closing(db.connect()) as con:
        merged = OwnerSettings(con, owner.id).update(body.model_dump(mode="json"))
    return MeSettingsResponse(build_id=response_build_id(request), settings=_settings(merged))


@router.get("/api/me/layout")
def get_layout(
    request: Request,
    db: UserDb,
    owner: CurrentOwner,
    page: Annotated[str, Query(min_length=1, max_length=40)] = "dashboard",
) -> LayoutResponse:
    with closing(db.connect()) as con:
        row = Layouts(con, owner.id).get(page)
    layout = Layout.model_validate(row.layout_json) if row is not None else None
    return LayoutResponse(build_id=response_build_id(request), layout=layout)


@router.put("/api/me/layout")
def put_layout(request: Request, body: Layout, db: UserDb, owner: CurrentOwner) -> LayoutResponse:
    """422 INVALID_REQUEST when a panel runs off the grid or two panels share an id."""
    seen: set[str] = set()
    for i, panel in enumerate(body.panels):
        if panel.x + panel.w > GRID_COLUMNS:
            raise ApiError(
                422, ErrorCode.INVALID_REQUEST,
                f"panel {panel.id!r} runs off the {GRID_COLUMNS}-column grid (x + w = "
                f"{panel.x + panel.w})", ["body", "panels", i, "w"],
            )  # fmt: skip
        if panel.id in seen:
            raise ApiError(
                422, ErrorCode.INVALID_REQUEST, f"panel {panel.id!r} appears twice",
                ["body", "panels", i, "id"],
            )  # fmt: skip
        seen.add(panel.id)
    with closing(db.connect()) as con:
        row = Layouts(con, owner.id).put(body.page, body.model_dump(mode="json"))
    return LayoutResponse(
        build_id=response_build_id(request), layout=Layout.model_validate(row.layout_json)
    )
