"""`/api/fund…` (WT-26): the paper fund. Paper only (principle 14). The mandate routes are WT-22's.

Reads never write: `GET` serves what the session loop stored (`glint fund replay`, later the
scheduled run). `POST /api/fund/init` starts the fund at the current build's last session with
mandate version 1 from config, in human mode, and processes that first session. Every figure
comes from the server; the browser does no NAV arithmetic (WT-34).
"""

import sqlite3

from fastapi import APIRouter, Request

from glint.api.build import Build
from glint.api.deps import CurrentBuild, response_build_id
from glint.api.errors import ApiError
from glint.api.owner import CurrentOwner, UserDb
from glint.contracts.api import ErrorCode
from glint.contracts.fund import (
    FundInitRequest,
    FundResponse,
    LedgerResponse,
    NavResponse,
    PositionsResponse,
    ScorecardResponse,
)
from glint.fund import engine, ledger, store, views
from glint.fund.prices import PriceBook
from glint.scorecard import read as scorecard_read
from glint.scorecard.build import scorecard

router = APIRouter(tags=["fund"])


def _prices(build: Build) -> PriceBook:
    prices = build.cached("fund_prices", lambda b: PriceBook.from_build(b.cursor(), b.build_id))
    if not prices.calendar:
        raise ApiError(
            503, ErrorCode.NO_BUILD, f"Build {build.build_id} has no {prices.benchmark} bars"
        )
    return prices


def _fund_or_404(con: sqlite3.Connection, owner_id: str) -> store.FundRecord:
    f = store.current(con, owner_id)
    if f is None:
        raise ApiError(404, ErrorCode.NOT_FOUND, "No fund yet: start one with POST /api/fund/init")
    return f


@router.get("/api/fund")
def get_fund(request: Request, owner: CurrentOwner, db: UserDb) -> FundResponse:
    """The fund and its headline figures; `fund` is null until `POST /api/fund/init`."""
    con = db.connect()
    try:
        f = store.current(con, owner.id)
        if f is None:
            return FundResponse(build_id=response_build_id(request), fund=None, summary=None)
        return FundResponse(
            build_id=response_build_id(request),
            fund=store.as_contract(con, owner.id, f),
            summary=views.summary(con, owner.id, f),
        )
    finally:
        con.close()


@router.post("/api/fund/init")
def init_fund(
    request: Request, body: FundInitRequest, owner: CurrentOwner, db: UserDb, build: CurrentBuild
) -> FundResponse:
    """Start the fund (one per owner in v1). 422 if one exists."""
    prices = _prices(build)
    con = db.connect()
    try:
        try:
            f = engine.open_fund(
                con, owner.id, prices, capital=body.starting_capital, name=body.name
            )
        except store.FundExistsError as exc:
            raise ApiError(422, ErrorCode.INVALID_REQUEST, str(exc), ["body", "name"]) from exc
        return FundResponse(
            build_id=response_build_id(request),
            fund=store.as_contract(con, owner.id, f),
            summary=views.summary(con, owner.id, f),
        )
    finally:
        con.close()


@router.get("/api/fund/positions")
def get_positions(
    request: Request, owner: CurrentOwner, db: UserDb, build: CurrentBuild
) -> PositionsResponse:
    """Positions and cash at the latest processed session, marked at its closes."""
    prices = _prices(build)
    con = db.connect()
    try:
        f = _fund_or_404(con, owner.id)
        session, positions, cash = views.positions(con, owner.id, f, prices)
    finally:
        con.close()
    return PositionsResponse(
        build_id=response_build_id(request), session=session, positions=positions, cash=cash
    )


@router.get("/api/fund/nav")
def get_nav(request: Request, owner: CurrentOwner, db: UserDb) -> NavResponse:
    """One point per processed session, SPY alongside. Price return only (D18)."""
    con = db.connect()
    try:
        f = _fund_or_404(con, owner.id)
        points = views.nav_points(con, owner.id, f.id)
    finally:
        con.close()
    return NavResponse(build_id=response_build_id(request), points=points)


@router.get("/api/fund/ledger")
def get_ledger(
    request: Request,
    owner: CurrentOwner,
    db: UserDb,
    tail: int | None = None,
) -> LedgerResponse:
    """Events in order (the last `tail` if given). `chain_verified` covers the whole ledger."""
    if tail is not None and tail < 1:
        raise ApiError(422, ErrorCode.INVALID_REQUEST, "tail must be at least 1", ["query", "tail"])
    con = db.connect()
    try:
        f = _fund_or_404(con, owner.id)
        events = ledger.events(con, owner.id, f.id, tail=tail)
        verified = ledger.verify_fund(con, owner.id, f.id).ok
    finally:
        con.close()
    return LedgerResponse(
        build_id=response_build_id(request), events=events, chain_verified=verified
    )


@router.get("/api/fund/scorecard")
def get_scorecard(
    request: Request, owner: CurrentOwner, db: UserDb, build: CurrentBuild
) -> ScorecardResponse:
    """The fund against SPY, the equal-weight screen and screen-only rules (shadow books,
    computed on read; nothing stored), with process metrics, calibration and honesty notices."""
    # WT-63: the user database is opened read-only; a write here would fail, not be stored.
    prices = _prices(build)
    con = scorecard_read.read_only(db.path)
    try:
        f = _fund_or_404(con, owner.id)
        card = scorecard(con, owner.id, f, prices)
    finally:
        con.close()
    return ScorecardResponse(build_id=response_build_id(request), scorecard=card)
