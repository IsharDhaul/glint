"""v1 (WT-12): saved screens, run diffs and watchlists. 501 until WT-12.

Deleting a whole screen or watchlist needs `?confirm=<its exact name>` (a missing one is a 422,
a wrong one CONFIRMATION_REQUIRED); removing one ticker from a watchlist doesn't.
"""

from typing import Annotated

from fastapi import APIRouter, Query

from glint.api.errors import not_implemented
from glint.contracts.api import (
    SavedScreen,
    SavedScreenIn,
    SavedScreenListResponse,
    SavedScreenRename,
    SavedScreensExport,
    SavedScreensExportResponse,
    ScreenRunDiffResponse,
    ScreenRunListResponse,
    ScreenRunResponse,
    WatchlistIn,
    WatchlistItemIn,
    WatchlistItemNote,
    WatchlistListResponse,
    WatchlistResponse,
)

router = APIRouter(tags=["v1"])

Confirm = Annotated[str, Query(description="The exact name of what is being deleted")]
"""Required: a DELETE without it fails validation (422) before the route runs."""


# --- Saved screens (export/import before /{screen_id}) -----------------------------------------


@router.get("/api/screens")
def list_screens() -> SavedScreenListResponse:
    raise not_implemented("WT-12")


@router.post("/api/screens", status_code=201)
def create_screen(body: SavedScreenIn) -> SavedScreen:
    raise not_implemented("WT-12")


@router.get("/api/screens/export")
def export_screens() -> SavedScreensExportResponse:
    raise not_implemented("WT-12")


@router.post("/api/screens/import", status_code=201)
def import_screens(body: SavedScreensExport) -> SavedScreenListResponse:
    raise not_implemented("WT-12")


@router.get("/api/screens/{screen_id}")
def get_screen(screen_id: str) -> SavedScreen:
    raise not_implemented("WT-12")


@router.put("/api/screens/{screen_id}")
def update_screen(screen_id: str, body: SavedScreenIn) -> SavedScreen:
    raise not_implemented("WT-12")


@router.patch("/api/screens/{screen_id}")
def rename_screen(screen_id: str, body: SavedScreenRename) -> SavedScreen:
    raise not_implemented("WT-12")


@router.delete("/api/screens/{screen_id}", status_code=204)
def delete_screen(screen_id: str, confirm: Confirm) -> None:
    raise not_implemented("WT-12")


@router.post("/api/screens/{screen_id}/duplicate", status_code=201)
def duplicate_screen(screen_id: str) -> SavedScreen:
    raise not_implemented("WT-12")


@router.get("/api/screens/{screen_id}/runs")
def list_screen_runs(screen_id: str) -> ScreenRunListResponse:
    raise not_implemented("WT-12")


@router.post("/api/screens/{screen_id}/runs")
def run_screen(screen_id: str) -> ScreenRunResponse:
    raise not_implemented("WT-12")


@router.get("/api/screens/{screen_id}/diff")
def screen_diff(screen_id: str) -> ScreenRunDiffResponse:
    raise not_implemented("WT-12")


# --- Watchlists --------------------------------------------------------------------------------


@router.get("/api/watchlists")
def list_watchlists() -> WatchlistListResponse:
    raise not_implemented("WT-12")


@router.post("/api/watchlists", status_code=201)
def create_watchlist(body: WatchlistIn) -> WatchlistResponse:
    raise not_implemented("WT-12")


@router.get("/api/watchlists/{watchlist_id}")
def get_watchlist(watchlist_id: str) -> WatchlistResponse:
    raise not_implemented("WT-12")


@router.patch("/api/watchlists/{watchlist_id}")
def rename_watchlist(watchlist_id: str, body: WatchlistIn) -> WatchlistResponse:
    raise not_implemented("WT-12")


@router.delete("/api/watchlists/{watchlist_id}", status_code=204)
def delete_watchlist(watchlist_id: str, confirm: Confirm) -> None:
    raise not_implemented("WT-12")


@router.post("/api/watchlists/{watchlist_id}/items")
def add_watchlist_item(watchlist_id: str, body: WatchlistItemIn) -> WatchlistResponse:
    raise not_implemented("WT-12")


@router.patch("/api/watchlists/{watchlist_id}/items/{ticker}")
def note_watchlist_item(
    watchlist_id: str, ticker: str, body: WatchlistItemNote
) -> WatchlistResponse:
    raise not_implemented("WT-12")


@router.delete("/api/watchlists/{watchlist_id}/items/{ticker}")
def remove_watchlist_item(watchlist_id: str, ticker: str) -> WatchlistResponse:
    raise not_implemented("WT-12")
