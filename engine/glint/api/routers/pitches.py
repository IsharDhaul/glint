"""`/api/pitches…` (WT-32): a pitch made from a stored research report, and its deck.

- `GET /api/pitches`: every pitch, newest first.
- `POST /api/pitches`: make a pitch from a report (long or short). This is the plain pitch: each
  section holds the report's claims and no prose; sizing comes from the limit checker. No model
  is called, so it answers at once. The prose path is not built yet.
- `GET /api/pitches/{id}`: one pitch.
- `GET /api/pitches/{id}/deck.pptx`: the deck. Every figure in it is a claim of the report.
"""

import sqlite3
from contextlib import closing

from fastapi import APIRouter, Request, Response

from glint.api.build import Build
from glint.api.deps import CurrentBuild, response_build_id
from glint.api.errors import ApiError
from glint.api.owner import CurrentOwner, UserDb
from glint.contracts.api import ErrorCode
from glint.contracts.pitch import PitchListResponse, PitchRequest, PitchResponse
from glint.fund.prices import PriceBook
from glint.pitch import service
from glint.pitch.deck import build_deck
from glint.research.store import get_digest, get_report
from glint.user.db import UserDbError

router = APIRouter(tags=["pitches"])

PPTX_MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.presentationml.presentation"


def _prices(build: Build) -> PriceBook:
    return build.cached("fund_prices", lambda b: PriceBook.from_build(b.cursor(), b.build_id))


def _db_error(exc: Exception) -> ApiError:
    return ApiError(503, ErrorCode.USER_DB_UNAVAILABLE, f"user database: {exc}")


@router.get("/api/pitches")
def list_pitches(request: Request, owner: CurrentOwner, db: UserDb) -> PitchListResponse:
    try:
        with closing(db.connect()) as con:
            pitches = service.list_pitches(con, owner.id)
    except (sqlite3.Error, UserDbError) as exc:
        raise _db_error(exc) from exc
    return PitchListResponse(build_id=response_build_id(request), pitches=pitches)


@router.post("/api/pitches")
def create_pitch(
    request: Request, body: PitchRequest, build: CurrentBuild, owner: CurrentOwner, db: UserDb
) -> PitchResponse:
    try:
        with closing(db.connect()) as con:
            pitch = service.make_pitch(
                con, owner.id, body.report_id, body.direction, prices=_prices(build)
            )
    except service.PitchError as exc:
        raise ApiError(404, ErrorCode.NOT_FOUND, exc.message) from exc
    except (sqlite3.Error, UserDbError) as exc:
        raise _db_error(exc) from exc
    return PitchResponse(build_id=response_build_id(request), pitch=pitch)


@router.get("/api/pitches/{pitch_id}")
def get_pitch(request: Request, pitch_id: str, owner: CurrentOwner, db: UserDb) -> PitchResponse:
    try:
        with closing(db.connect()) as con:
            pitch = service.get_pitch(con, owner.id, pitch_id)
    except (sqlite3.Error, UserDbError) as exc:
        raise _db_error(exc) from exc
    if pitch is None:
        raise ApiError(404, ErrorCode.NOT_FOUND, f"No pitch {pitch_id!r}")
    return PitchResponse(build_id=response_build_id(request), pitch=pitch)


@router.get(
    "/api/pitches/{pitch_id}/deck.pptx",
    response_class=Response,
    responses={
        200: {"content": {PPTX_MEDIA_TYPE: {}}, "description": "The deck (Lamplight paper)"}
    },
)
def get_deck(pitch_id: str, owner: CurrentOwner, db: UserDb) -> Response:
    try:
        with closing(db.connect()) as con:
            pitch = service.get_pitch(con, owner.id, pitch_id)
            report = get_report(con, owner.id, pitch.report_id) if pitch else None
            digest = get_digest(con, owner.id, pitch.report_id) if pitch else None
    except (sqlite3.Error, UserDbError) as exc:
        raise _db_error(exc) from exc
    if pitch is None or report is None or digest is None:
        raise ApiError(404, ErrorCode.NOT_FOUND, f"No pitch {pitch_id!r}")
    name = f"glint-{pitch.ticker.lower()}-{pitch.direction.value}-pitch.pptx"
    return Response(
        build_deck(pitch, report, digest),
        media_type=PPTX_MEDIA_TYPE,
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )
