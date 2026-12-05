"""v1 (WT-12): saved screens, run history and diffs, watchlists, JSON export and import.

Every route takes `CurrentOwner` and every read or write goes through an owner-scoped
repository (`glint.user.repos`): another owner's screen is a 404, the same as a missing one.

Deleting a whole screen or watchlist needs `?confirm=<its exact name>` (missing: 422; wrong:
409 CONFIRMATION_REQUIRED). Removing one ticker from a watchlist doesn't.

Run history (docs/decisions/WT-12.md): the pipeline never opens user.sqlite (principle 9), so
runs happen in the API. `GET /api/screens` runs every saved screen that has no run on the
current build yet; `POST /api/screens/{id}/runs` runs one now; `GET /api/screens/{id}/diff`
runs it first if the current build has no run. A screen that no longer fits the build's
registry keeps its last run in the list and answers 422 INVALID_SCREEN when run directly.
"""

import sqlite3
from collections.abc import Generator
from contextlib import closing, contextmanager
from datetime import UTC, datetime
from typing import Annotated

import duckdb
from fastapi import APIRouter, Depends, Query, Request, Response

from glint.api.build import Build, BuildManager, BuildUnavailableError
from glint.api.deps import CurrentBuild, builds, response_build_id
from glint.api.errors import ApiError
from glint.api.owner import CurrentOwner, UserDb
from glint.api.search import SearchIndex
from glint.contracts.api import (
    ErrorCode,
    SavedScreen,
    SavedScreenIn,
    SavedScreenListResponse,
    SavedScreenRename,
    SavedScreensExport,
    SavedScreensExportResponse,
    ScreenRunDiff,
    ScreenRunDiffResponse,
    ScreenRunListResponse,
    ScreenRunResponse,
    ScreenRunSummary,
    Watchlist,
    WatchlistIn,
    WatchlistItem,
    WatchlistItemIn,
    WatchlistItemNote,
    WatchlistListResponse,
    WatchlistResponse,
)
from glint.contracts.screen import Screen
from glint.contracts.user import SavedScreenRow, ScreenRunRow, WatchlistRow
from glint.core.errors import ContractError
from glint.core.log import get_logger, log_event
from glint.user.db import UserDatabase
from glint.user.repos import (
    ConfirmationError,
    NotFoundError,
    SavedScreens,
    ScreenRuns,
    Watchlists,
)
from glint.user.runs import evaluate, membership_hash

log = get_logger(__name__)

router = APIRouter(tags=["v1"])

Confirm = Annotated[str, Query(description="The exact name of what is being deleted")]
"""Required: a DELETE without it fails validation (422) before the route runs."""

NOT_FOUND = {
    "saved screen": ErrorCode.UNKNOWN_SCREEN,
    "watchlist": ErrorCode.UNKNOWN_WATCHLIST,
    "watchlist item": ErrorCode.UNKNOWN_TICKER,
}


@contextmanager
def _user(db: UserDatabase) -> Generator[sqlite3.Connection]:
    """One connection per request; repository errors become the API's error codes."""
    with closing(db.connect()) as con:
        try:
            yield con
        except NotFoundError as exc:
            code = NOT_FOUND.get(exc.kind, ErrorCode.NOT_FOUND)
            if exc.kind == "watchlist item":
                raise ApiError(404, code, f"{exc.key} isn't on this watchlist") from exc
            raise ApiError(404, code, f"No {exc.kind} with id {exc.key!r}") from exc
        except ConfirmationError as exc:
            raise ApiError(409, ErrorCode.CONFIRMATION_REQUIRED, exc.message) from exc
        except sqlite3.OperationalError as exc:  # e.g. locked past the busy timeout
            raise ApiError(
                503, ErrorCode.USER_DB_UNAVAILABLE, f"user database busy or unavailable: {exc}"
            ) from exc


def _current_build(manager: BuildManager) -> Build | None:
    try:
        return manager.get()
    except BuildUnavailableError:
        return None


# --- shapes --------------------------------------------------------------------------------------


def _summary(run: ScreenRunRow) -> ScreenRunSummary:
    return ScreenRunSummary(
        id=run.id,
        build_id=run.build_id,
        run_at=run.run_at,
        universe_count=int(run.counts_json["universe"]),
        total=int(run.counts_json["total"]),
        tickers=sorted(run.tickers_json),
    )


def _saved(row: SavedScreenRow, runs: ScreenRuns | None) -> SavedScreen:
    """`last_run` is the newest run of *these* filters: after an edit, a run of the old ones
    describes a different screen, so it isn't shown as this one's."""
    screen = Screen.model_validate(row.screen_json)
    last = runs.latest_matching(row.id, membership_hash(screen)) if runs is not None else None
    return SavedScreen(
        id=row.id,
        name=row.name,
        screen=screen,
        created=row.created_at,
        updated=row.updated_at,
        last_run=_summary(last) if last is not None else None,
    )


def _watchlist(repo: Watchlists, row: WatchlistRow) -> Watchlist:
    items = [
        WatchlistItem(ticker=i.ticker, note=i.note, added_at=i.added_at) for i in repo.items(row.id)
    ]
    return Watchlist(id=row.id, name=row.name, created=row.created_at, items=items)


def _screen_json(screen: Screen) -> dict[str, object]:
    return screen.model_dump(mode="json")


# --- runs ----------------------------------------------------------------------------------------


def _run_on(
    con: sqlite3.Connection, owner_id: str, row: SavedScreenRow, build: Build
) -> ScreenRunRow:
    """Run a saved screen on `build` (idempotent per build and membership hash) and store it.
    Raises InvalidScreenError (422) when the screen no longer fits the build's registry."""
    runs = ScreenRuns(con, owner_id)
    screen = Screen.model_validate(row.screen_json)
    existing = runs.on_build(row.id, build.build_id)
    if existing is not None and existing.screen_hash == membership_hash(screen):
        return existing  # already run on this build with these filters: no need to evaluate
    ev = evaluate(build.cursor(), screen, build.registry, build.build_id)
    return runs.record(row.id, ev)


def _ensure_runs(con: sqlite3.Connection, owner_id: str, build: Build | None) -> None:
    """Run every saved screen with no run of its current filters on the current build (the
    "on a new build" path). One screen failing never fails the list: it keeps its last run and
    the reason goes to the log."""
    if build is None:
        return
    for row in SavedScreens(con, owner_id).all():
        try:
            _run_on(con, owner_id, row, build)
        except ContractError as exc:  # InvalidScreenError: no longer fits the registry
            log_event(log, "saved_screen_not_run", screen=row.id, error=str(exc))
        except NotFoundError:  # deleted while the list was being refreshed
            continue
        except duckdb.Error as exc:
            log_event(log, "saved_screen_not_run", screen=row.id, error=str(exc))


# --- saved screens -------------------------------------------------------------------------------


@router.get("/api/screens")
def list_screens(
    request: Request, db: UserDb, owner: CurrentOwner,
    manager: Annotated[BuildManager, Depends(builds)],
) -> SavedScreenListResponse:  # fmt: skip
    build = _current_build(manager)
    with _user(db) as con:
        _ensure_runs(con, owner.id, build)
        runs = ScreenRuns(con, owner.id)
        screens = [_saved(r, runs) for r in SavedScreens(con, owner.id).all()]
    return SavedScreenListResponse(build_id=response_build_id(request), screens=screens)


@router.post("/api/screens", status_code=201)
def create_screen(body: SavedScreenIn, db: UserDb, owner: CurrentOwner) -> SavedScreen:
    with _user(db) as con:
        row = SavedScreens(con, owner.id).create(body.name, _screen_json(body.screen))
    return _saved(row, None)


@router.get("/api/screens/export")
def export_screens(request: Request, db: UserDb, owner: CurrentOwner) -> SavedScreensExportResponse:
    with _user(db) as con:
        rows = SavedScreens(con, owner.id).all()
    export = SavedScreensExport(
        exported_at=datetime.now(UTC),
        screens=[
            SavedScreenIn(name=r.name, screen=Screen.model_validate(r.screen_json)) for r in rows
        ],
    )
    return SavedScreensExportResponse(build_id=response_build_id(request), export=export)


@router.post("/api/screens/import", status_code=201)
def import_screens(
    request: Request, body: SavedScreensExport, db: UserDb, owner: CurrentOwner
) -> SavedScreenListResponse:
    """Every screen in the file becomes a new saved screen (new ids; nothing is overwritten)."""
    with _user(db) as con:
        repo = SavedScreens(con, owner.id)
        rows = repo.create_many([(s.name, _screen_json(s.screen)) for s in body.screens])
    return SavedScreenListResponse(
        build_id=response_build_id(request), screens=[_saved(r, None) for r in rows]
    )


@router.get("/api/screens/{screen_id}")
def get_screen(screen_id: str, db: UserDb, owner: CurrentOwner) -> SavedScreen:
    with _user(db) as con:
        row = SavedScreens(con, owner.id).get(screen_id)
        return _saved(row, ScreenRuns(con, owner.id))


@router.put("/api/screens/{screen_id}")
def update_screen(
    screen_id: str, body: SavedScreenIn, db: UserDb, owner: CurrentOwner
) -> SavedScreen:
    with _user(db) as con:
        row = SavedScreens(con, owner.id).replace(screen_id, body.name, _screen_json(body.screen))
        return _saved(row, ScreenRuns(con, owner.id))


@router.patch("/api/screens/{screen_id}")
def rename_screen(
    screen_id: str, body: SavedScreenRename, db: UserDb, owner: CurrentOwner
) -> SavedScreen:
    with _user(db) as con:
        row = SavedScreens(con, owner.id).rename(screen_id, body.name)
        return _saved(row, ScreenRuns(con, owner.id))


@router.delete("/api/screens/{screen_id}", status_code=204)
def delete_screen(screen_id: str, confirm: Confirm, db: UserDb, owner: CurrentOwner) -> Response:
    with _user(db) as con:
        SavedScreens(con, owner.id).delete(screen_id, confirm)
    return Response(status_code=204)


@router.post("/api/screens/{screen_id}/duplicate", status_code=201)
def duplicate_screen(screen_id: str, db: UserDb, owner: CurrentOwner) -> SavedScreen:
    with _user(db) as con:
        return _saved(SavedScreens(con, owner.id).duplicate(screen_id), None)


@router.get("/api/screens/{screen_id}/runs")
def list_screen_runs(
    request: Request, screen_id: str, db: UserDb, owner: CurrentOwner
) -> ScreenRunListResponse:
    with _user(db) as con:
        runs = ScreenRuns(con, owner.id).all(screen_id)
    return ScreenRunListResponse(
        build_id=response_build_id(request), screen_id=screen_id, runs=[_summary(r) for r in runs]
    )


@router.post("/api/screens/{screen_id}/runs")
def run_screen(
    screen_id: str, build: CurrentBuild, db: UserDb, owner: CurrentOwner
) -> ScreenRunResponse:
    with _user(db) as con:
        row = SavedScreens(con, owner.id).get(screen_id)
        run = _run_on(con, owner.id, row, build)
    return ScreenRunResponse(build_id=build.build_id, run=_summary(run))


@router.get("/api/screens/{screen_id}/diff")
def screen_diff(
    screen_id: str, build: CurrentBuild, db: UserDb, owner: CurrentOwner
) -> ScreenRunDiffResponse:
    """Entered and left between the current build's run and the run before it."""
    with _user(db) as con:
        row = SavedScreens(con, owner.id).get(screen_id)
        run = _run_on(con, owner.id, row, build)
    assert run.diff_json is not None, "every run stored since USER_SCHEMA_VERSION 2 has a diff"
    return ScreenRunDiffResponse(
        build_id=build.build_id, diff=ScreenRunDiff.model_validate(run.diff_json)
    )


# --- watchlists ----------------------------------------------------------------------------------


def _index(build: Build) -> SearchIndex:
    return build.cached("search", lambda b: SearchIndex.from_connection(b.cursor()))


@router.get("/api/watchlists")
def list_watchlists(request: Request, db: UserDb, owner: CurrentOwner) -> WatchlistListResponse:
    with _user(db) as con:
        repo = Watchlists(con, owner.id)
        lists = [_watchlist(repo, w) for w in repo.all()]
    return WatchlistListResponse(build_id=response_build_id(request), watchlists=lists)


@router.post("/api/watchlists", status_code=201)
def create_watchlist(
    request: Request, body: WatchlistIn, db: UserDb, owner: CurrentOwner
) -> WatchlistResponse:
    with _user(db) as con:
        repo = Watchlists(con, owner.id)
        wl = _watchlist(repo, repo.create(body.name))
    return WatchlistResponse(build_id=response_build_id(request), watchlist=wl)


@router.get("/api/watchlists/{watchlist_id}")
def get_watchlist(
    request: Request, watchlist_id: str, db: UserDb, owner: CurrentOwner
) -> WatchlistResponse:
    with _user(db) as con:
        repo = Watchlists(con, owner.id)
        wl = _watchlist(repo, repo.get(watchlist_id))
    return WatchlistResponse(build_id=response_build_id(request), watchlist=wl)


@router.patch("/api/watchlists/{watchlist_id}")
def rename_watchlist(
    request: Request, watchlist_id: str, body: WatchlistIn, db: UserDb, owner: CurrentOwner
) -> WatchlistResponse:
    with _user(db) as con:
        repo = Watchlists(con, owner.id)
        wl = _watchlist(repo, repo.rename(watchlist_id, body.name))
    return WatchlistResponse(build_id=response_build_id(request), watchlist=wl)


@router.delete("/api/watchlists/{watchlist_id}", status_code=204)
def delete_watchlist(
    watchlist_id: str, confirm: Confirm, db: UserDb, owner: CurrentOwner
) -> Response:
    with _user(db) as con:
        Watchlists(con, owner.id).delete(watchlist_id, confirm)
    return Response(status_code=204)


@router.post("/api/watchlists/{watchlist_id}/items")
def add_watchlist_item(
    watchlist_id: str, body: WatchlistItemIn, build: CurrentBuild, db: UserDb, owner: CurrentOwner
) -> WatchlistResponse:
    """The ticker must name a company in the current build (404 UNKNOWN_TICKER); it's stored
    as the build lists it (`brk.b` → `BRK.B`)."""
    found = _index(build).lookup(body.ticker)
    if found is None:
        raise ApiError(404, ErrorCode.UNKNOWN_TICKER, f"No company with ticker {body.ticker!r}")
    with _user(db) as con:
        repo = Watchlists(con, owner.id)
        repo.add(watchlist_id, found[1], body.note)
        wl = _watchlist(repo, repo.get(watchlist_id))
    return WatchlistResponse(build_id=build.build_id, watchlist=wl)


@router.patch("/api/watchlists/{watchlist_id}/items/{ticker}")
def note_watchlist_item(
    request: Request,
    watchlist_id: str,
    ticker: str,
    *,
    body: WatchlistItemNote,
    db: UserDb,
    owner: CurrentOwner,
) -> WatchlistResponse:
    with _user(db) as con:
        repo = Watchlists(con, owner.id)
        repo.note(watchlist_id, ticker, body.note)
        wl = _watchlist(repo, repo.get(watchlist_id))
    return WatchlistResponse(build_id=response_build_id(request), watchlist=wl)


@router.delete("/api/watchlists/{watchlist_id}/items/{ticker}")
def remove_watchlist_item(
    request: Request, watchlist_id: str, ticker: str, db: UserDb, owner: CurrentOwner
) -> WatchlistResponse:
    with _user(db) as con:
        repo = Watchlists(con, owner.id)
        repo.remove(watchlist_id, ticker)
        wl = _watchlist(repo, repo.get(watchlist_id))
    return WatchlistResponse(build_id=response_build_id(request), watchlist=wl)
