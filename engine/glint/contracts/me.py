"""`/api/me…` bodies (PLAN.md §4.7; built in WT-12). One local owner, no login (D4)."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from glint.contracts.api import ApiResponse
from glint.contracts.enums import Theme


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Owner(_Model):
    id: str
    name: str
    is_local: bool
    created_at: datetime


class MeResponse(ApiResponse):
    owner: Owner


class MeSettings(_Model):
    theme: Theme = Theme.NIGHT


class MeSettingsResponse(ApiResponse):
    settings: MeSettings


class LayoutPanel(_Model):
    """One dashboard panel on a 12-column grid."""

    id: str = Field(description="Panel kind, e.g. nav, funnel, watchlist")
    x: int = Field(ge=0, lt=12)
    y: int = Field(ge=0)
    w: int = Field(ge=1, le=12)
    h: int = Field(ge=1)


class Layout(_Model):
    page: str = Field(default="dashboard")
    panels: list[LayoutPanel]


class LayoutResponse(ApiResponse):
    layout: Layout | None = Field(description="Null until the owner saves one: use the default")
