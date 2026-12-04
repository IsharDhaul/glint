"""`/api/fund/mandate` (WT-22): the mandate, versioned per fund.

GET returns the fund's latest version. PUT appends the next version: nothing is edited in place
(the `mandates` table is insert-only). A PUT can change limits but can't remove one: it is
refused with 422 if a limit is unset or shorts are allowed (fund v1, D5). Whatever version is
current, `glint.fund.limits.check` enforces it (principle 11).
"""

from fastapi import APIRouter, Request

from glint.api.deps import response_build_id
from glint.api.errors import ApiError
from glint.api.owner import CurrentOwner, UserDb
from glint.contracts.api import ErrorCode
from glint.contracts.fund import MandateLimits, MandateResponse
from glint.fund import mandate as store

router = APIRouter(tags=["fund"])


def _fund_or_404(db: UserDb, owner_id: str) -> str:
    con = db.connect()
    try:
        return store.current_fund_id(con, owner_id)
    except store.NoFundError as exc:
        raise ApiError(404, ErrorCode.NOT_FOUND, str(exc)) from exc
    finally:
        con.close()


@router.get("/api/fund/mandate")
def get_mandate(request: Request, owner: CurrentOwner, db: UserDb) -> MandateResponse:
    """The fund's current mandate. 404 NOT_FOUND before the fund is started."""
    fund_id = _fund_or_404(db, owner.id)
    con = db.connect()
    try:
        current = store.current_mandate(con, owner.id, fund_id)
    except store.MandateError as exc:
        raise ApiError(404, ErrorCode.NOT_FOUND, str(exc)) from exc
    finally:
        con.close()
    return MandateResponse(build_id=response_build_id(request), mandate=current)


@router.put("/api/fund/mandate")
def put_mandate(
    request: Request, body: MandateLimits, owner: CurrentOwner, db: UserDb
) -> MandateResponse:
    """A change is a new version; nothing is edited in place."""
    found = store.problems(body)
    if found:
        raise ApiError(422, ErrorCode.INVALID_REQUEST, "mandate refused: " + "; ".join(found))
    fund_id = _fund_or_404(db, owner.id)
    con = db.connect()
    try:
        created = store.new_version(con, owner.id, fund_id, body)
    except store.MandateError as exc:  # no fund, or a fund that was never given version 1
        raise ApiError(404, ErrorCode.NOT_FOUND, str(exc)) from exc
    finally:
        con.close()
    return MandateResponse(build_id=response_build_id(request), mandate=created)
