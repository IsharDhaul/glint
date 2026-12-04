"""`GET /api/jobs/{id}` (WT-21): a background job's status, for the owner who started it."""

import sqlite3
from contextlib import closing

from fastapi import APIRouter

from glint.api.errors import ApiError
from glint.api.owner import CurrentOwner, UserDb
from glint.contracts.api import ErrorCode
from glint.contracts.llm import Job, JobResponse
from glint.jobs.store import get_job as read_job

router = APIRouter(tags=["llm"])


@router.get("/api/jobs/{job_id}")
def get_job(job_id: str, owner: CurrentOwner, db: UserDb) -> JobResponse:
    # 404 for an unknown id and for another owner's job alike: ids don't leak across owners.
    # (A comment, not a docstring: a docstring would change the generated OpenAPI contract.)
    try:
        with closing(db.connect()) as con:
            row = read_job(con, owner.id, job_id)
    except sqlite3.Error as exc:
        raise ApiError(503, ErrorCode.USER_DB_UNAVAILABLE, f"user database: {exc}") from exc
    if row is None:
        raise ApiError(404, ErrorCode.NOT_FOUND, f"No job {job_id!r}")
    job = Job.model_validate(row.model_dump(exclude={"owner_id"}))
    return JobResponse(build_id=None, job=job)
