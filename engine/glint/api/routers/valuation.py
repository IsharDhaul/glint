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
from glint.contracts.config import Range, ValuationConfig, load_valuation
from glint.contracts.enums import AssumptionSetter
from glint.contracts.valuation import (
    AssumptionRange,
    CompsResponse,
    DcfConfigResponse,
    DcfRequest,
    DcfResponse,
    YearsRange,
)
from glint.user.db import UserDbError
from glint.valuation.comps import build_comps
from glint.valuation.service import AssumptionError, build_dcf, defaults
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


def _range(name: str, r: Range) -> AssumptionRange:
    if r.default is None or r.min is None or r.max is None:
        raise ApiError(
            500, ErrorCode.INTERNAL, f"config/valuation.yaml: dcf.{name} needs default, min and max"
        )
    return AssumptionRange(default=r.default, min=r.min, max=r.max)


@router.get("/api/valuation/config")
def get_dcf_config(build: CurrentBuild) -> DcfConfigResponse:
    """The DCF's default assumptions and the ranges a request may choose from, read from
    `config/valuation.yaml` (fractions). The page limits its sliders to these."""
    dcf = config().dcf
    gap, years = dcf.min_discount_minus_terminal, dcf.explicit_years
    if gap is None or years is None:
        raise ApiError(
            500, ErrorCode.INTERNAL,
            "config/valuation.yaml: dcf.explicit_years and min_discount_minus_terminal are needed",
        )  # fmt: skip
    return DcfConfigResponse(
        build_id=build.build_id,
        growth=_range("growth", dcf.growth),
        discount_rate=_range("discount_rate", dcf.discount_rate),
        terminal_growth=_range("terminal_growth", dcf.terminal_growth),
        years=YearsRange(default=years, min=1, max=years),
        min_discount_minus_terminal=gap,
    )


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


@router.get("/api/valuation/{ticker}/dcf")
def get_default_dcf(build: CurrentBuild, ticker: str) -> DcfResponse:
    """The DCF on the configured defaults (`set_by: default`), with its inputs and sources, or n/m
    with the reason. A read: nothing is stored, so a page can show it on load. Choosing other
    assumptions is the POST."""
    cik = _cik(build, ticker)
    try:
        return build_dcf(
            build.cursor(), cik, assumptions=defaults(config().dcf),
            set_by=AssumptionSetter.DEFAULT, cfg=config().dcf, build_id=build.build_id,
        )  # fmt: skip
    except KeyError:
        raise ApiError(
            404, ErrorCode.UNKNOWN_TICKER, f"No company with ticker {ticker!r}"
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
