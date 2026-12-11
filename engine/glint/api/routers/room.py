"""`/api/room…` (WT-33): the agent room. The mode route is WT-35's (`routers/mode.py`).

- `POST /api/room/proposals` opens a debate on a name (202) and runs it on the job runner; the
  response is the debate as it starts. Follow it with the events stream or `GET …/debates/{id}`.
- `GET /api/room/debates/{id}/events` streams one server-sent event per finished turn, check or
  decision, and a `status` event on every change (D21: a turn only after grounding).
- `POST /api/room/decisions/{id}` is your decision: approve at any size up to the checked size
  (the PM's size if you give none), or reject. The limit checker runs once more first.

Paper only (principle 14): an approved trade becomes a paper order that fills at the next close.
"""

import sqlite3
from contextlib import closing

from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse

from glint.agents import store
from glint.agents.debate import DecisionError, NoReportError, Room, open_debate, run_debate
from glint.agents.debate import decide as decide_trade
from glint.agents.events import stream
from glint.agents.runner import SecEvidence, next_reviews
from glint.api.build import Build
from glint.api.deps import CurrentBuild, response_build_id
from glint.api.errors import ApiError
from glint.api.owner import CurrentOwner, UserDb
from glint.api.search import SearchIndex
from glint.contracts.api import ErrorCode
from glint.contracts.enums import DecisionOutcome
from glint.contracts.room import (
    DebateListResponse,
    DebateResponse,
    DecisionRequest,
    DecisionResponse,
    NextReviewsResponse,
    ProposalRequest,
    RoomEvent,
)
from glint.core.paths import Paths
from glint.core.settings import get_settings
from glint.fund.clock import SystemClock
from glint.fund.prices import PriceBook
from glint.jobs.runner import JobOutput, runner_for
from glint.llm.client import Gateway
from glint.llm.gateway import open_gateway
from glint.user.db import UserDatabase

router = APIRouter(tags=["room"])

JOB_KIND = "agent_debate"


def make_gateway(user_db: UserDatabase) -> Gateway:
    """The gateway a debate uses (tests replace it)."""
    return open_gateway(get_settings(), user_db=user_db)


def make_clock(prices: PriceBook) -> SystemClock:
    """The clock a debate reads its session from (tests replace it with a replay clock)."""
    return SystemClock(prices.calendar)


def _prices(build: Build) -> PriceBook:
    prices = build.cached("fund_prices", lambda b: PriceBook.from_build(b.cursor(), b.build_id))
    if not prices.calendar:
        raise ApiError(
            503, ErrorCode.NO_BUILD, f"Build {build.build_id} has no {prices.benchmark} bars"
        )
    return prices


def _room(build: Build, db: UserDatabase) -> Room:
    index = build.cached("search", lambda b: SearchIndex.from_connection(b.cursor()))
    prices = _prices(build)
    return Room(
        user_db=db,
        prices=prices,
        gateway=make_gateway(db),
        clock=make_clock(prices),
        tickers=lambda t: index.lookup(t) is not None,
    )


def _read(db: UserDatabase, owner_id: str, debate_id: str) -> store.DebateRecord:
    try:
        with closing(db.connect()) as con:
            return store.read(con, owner_id, debate_id)
    except store.DebateNotFoundError as exc:
        raise ApiError(404, ErrorCode.NOT_FOUND, f"No debate {debate_id!r}") from exc


@router.post("/api/room/proposals", status_code=202)
def create_proposal(
    request: Request, body: ProposalRequest, build: CurrentBuild, owner: CurrentOwner, db: UserDb
) -> DebateResponse:
    """Open a debate and run it in the background. 404 for an unknown ticker or no fund; 422
    when the name has no research report on the current build."""
    room = _room(build, db)
    try:
        record = open_debate(room, body)
    except NoReportError as exc:
        raise ApiError(422, ErrorCode.INVALID_REQUEST, exc.message, ["body", "ticker"]) from exc
    except store.RoomError as exc:
        code = ErrorCode.UNKNOWN_TICKER if "ticker" in exc.message else ErrorCode.NOT_FOUND
        raise ApiError(404, code, exc.message) from exc
    pid = record.proposal.id

    def run() -> JobOutput:
        run_debate(room, pid)
        return JobOutput(ref_kind="proposal", ref_id=pid)

    try:
        runner_for(db).submit(JOB_KIND, run)
    except sqlite3.Error as exc:
        raise ApiError(503, ErrorCode.USER_DB_UNAVAILABLE, f"user database: {exc}") from exc
    return DebateResponse(build_id=response_build_id(request), debate=record.debate())


@router.get("/api/room/debates")
def list_debates(request: Request, owner: CurrentOwner, db: UserDb) -> DebateListResponse:
    with closing(db.connect()) as con:
        debates = store.summaries(con, owner.id)
    return DebateListResponse(build_id=response_build_id(request), debates=debates)


def review_paths() -> Paths:
    """Where the SEC download is: a review's filing index is read from it (tests replace it)."""
    return Paths.from_settings()


@router.get("/api/fund/reviews/next", tags=["fund"])
def get_next_reviews(
    request: Request, build: CurrentBuild, owner: CurrentOwner, db: UserDb
) -> NextReviewsResponse:
    """When each holding is next reviewed, as `glint fund review --dry-run` would judge it now:
    due now (with what fires), due from a date (the last look + `reviews.every_days`), or
    unavailable with the reason. Reads the ledger, the build's prices and the SEC filing index
    on disk; asks no model and writes nothing. 404 with no fund."""
    room = _room(build, db)
    room.evidence = SecEvidence(paths=review_paths(), prices=room.prices, labeller=None)
    found = next_reviews(room)
    if found is None:
        raise ApiError(404, ErrorCode.NOT_FOUND, "No fund yet: start one with POST /api/fund/init")
    return NextReviewsResponse(
        build_id=response_build_id(request), session=found.session,
        processed_through=found.processed_through, reviews=found.reviews, notes=found.notes,
    )  # fmt: skip


@router.get("/api/room/debates/{debate_id}")
def get_debate(request: Request, debate_id: str, owner: CurrentOwner, db: UserDb) -> DebateResponse:
    record = _read(db, owner.id, debate_id)
    return DebateResponse(build_id=response_build_id(request), debate=record.debate())


@router.get(
    "/api/room/debates/{debate_id}/events",
    response_class=StreamingResponse,
    responses={
        200: {
            "model": RoomEvent,
            "content": {"text/event-stream": {}},
            "description": "Server-sent events, one RoomEvent per finished turn (D21)",
        }
    },
)
def debate_events(debate_id: str, owner: CurrentOwner, db: UserDb) -> StreamingResponse:
    _read(db, owner.id, debate_id)  # 404 before the stream starts
    return StreamingResponse(
        stream(lambda: _read(db, owner.id, debate_id)),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post("/api/room/decisions/{debate_id}")
def decide(
    request: Request,
    debate_id: str,
    body: DecisionRequest,
    *,
    build: CurrentBuild,
    owner: CurrentOwner,
    db: UserDb,
) -> DecisionResponse:
    """Your decision. 422 when the debate isn't awaiting one or the size is past the checked
    size; the response is the debate with the decision (and the final check) in it."""
    _read(db, owner.id, debate_id)
    room = _room(build, db)
    try:
        record = decide_trade(
            room, debate_id, DecisionOutcome(body.outcome), size=body.size, reason=body.reason
        )
    except DecisionError as exc:
        raise ApiError(422, ErrorCode.INVALID_REQUEST, exc.message, ["body"]) from exc
    return DecisionResponse(build_id=response_build_id(request), debate=record.debate())
