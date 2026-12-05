"""`/api/valuation/{ticker}/…` (WT-25): comps and DCF from the build.

Comps read only. A DCF is computed on the assumptions in the body, which must sit inside the ranges
in `config/valuation.yaml` (422 otherwise, one sentence per problem), and is stored in the user
database with who set the assumptions (principle 10).
"""

import sqlite3
from functools import cache

from fastapi import APIRouter

from glint.api.build import Build
from glint.api.deps import CurrentBuild
from glint.api.errors import ApiError
from glint.api.owner import CurrentOwner, UserDb
from glint.api.search import SearchIndex
from glint.contracts.api import ErrorCode
from glint.contracts.config import ValuationConfig, load_valuation
from glint.contracts.valuation import CompsResponse, DcfRequest, DcfResponse
from glint.user.db import UserDbError
from glint.valuation.comps import build_comps
from glint.valuation.service import AssumptionError, build_dcf
from glint.valuation.store import record_dcf

router = APIRouter(tags=["valuation"])


@cache
def config() -> ValuationConfig:
    return load_valuation()


def _cik(build: Build, ticker: str) -> str:
    found = build.cached("search", lambda b: SearchIndex.from_connection(b.cursor())).lookup(
        ticker.strip().upper()
    )
    if found is None:
        raise ApiError(404, ErrorCode.UNKNOWN_TICKER, f"No company with ticker {ticker!r}")
    return found[0].cik


@router.get("/api/valuation/{ticker}/comps")
def get_comps(build: CurrentBuild, ticker: str) -> CompsResponse:
    """Peers in the same sector and SIC group within a size band (or the whole sector in the band,
    with SMALL_PEER_GROUP), each metric's median and the company's percentile. Peers with
    EXTREME_VALUE are listed but left out of that metric's median."""
    cik = _cik(build, ticker)
    try:
        return build_comps(build.cursor(), cik, config().peers, build.registry, build.build_id)
    except KeyError:
        raise ApiError(
            404, ErrorCode.UNKNOWN_TICKER, f"{ticker!r} has no metrics in this build"
        ) from None


@router.post("/api/valuation/{ticker}/dcf")
def post_dcf(
    build: CurrentBuild, ticker: str, body: DcfRequest, owner: CurrentOwner, db: UserDb
) -> DcfResponse:
    """Value per share, the terminal value's share and the growth today's price implies, on the
    given assumptions (fractions: 0.08 is 8%). n/m with a reason when a DCF isn't meaningful
    (negative free cash flow, a bank). Stored with `set_by`."""
    cik = _cik(build, ticker)
    try:
        response = build_dcf(
            build.cursor(), cik, assumptions=body.assumptions, set_by=body.set_by,
            cfg=config().dcf, build_id=build.build_id,
        )  # fmt: skip
    except AssumptionError as exc:
        raise ApiError(
            422, ErrorCode.INVALID_REQUEST, "; ".join(exc.problems), ["body", "assumptions"]
        ) from None
    except KeyError:
        raise ApiError(
            404, ErrorCode.UNKNOWN_TICKER, f"No company with ticker {ticker!r}"
        ) from None
    try:
        con = db.connect()
        try:
            record_dcf(con, owner.id, cik, response)
        finally:
            con.close()
    except (sqlite3.Error, UserDbError) as exc:
        raise ApiError(503, ErrorCode.USER_DB_UNAVAILABLE, f"user database: {exc}") from exc
    return response
