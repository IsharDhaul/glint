"""The `jobs` table: one row per background job, its status moving queued → running → done|failed.

Every read and write is scoped by owner (D4). `jobs` isn't insert-only: a job's status is state
that changes, and nothing else in the user database refers to it by status.
"""

import sqlite3
from datetime import datetime

from glint.contracts.enums import JobStatus
from glint.contracts.user import JobRow
from glint.user.db import new_id

_COLUMNS = tuple(JobRow.model_fields)
_ERROR_MAX_CHARS = 2_000


def _ts(value: datetime | None) -> str | None:
    return value.isoformat(timespec="microseconds") if value is not None else None


def _row(r: sqlite3.Row) -> JobRow:
    return JobRow.model_validate(dict(r))


def create_job(
    con: sqlite3.Connection,
    *,
    owner_id: str,
    kind: str,
    now: datetime,
    ref_kind: str | None = None,
    ref_id: str | None = None,
) -> JobRow:
    job = JobRow(
        id=new_id(),
        owner_id=owner_id,
        kind=kind,
        status=JobStatus.QUEUED,
        ref_kind=ref_kind,
        ref_id=ref_id,
        error=None,
        created_at=now,
        started_at=None,
        finished_at=None,
    )
    con.execute(
        f"INSERT INTO jobs ({', '.join(_COLUMNS)}) VALUES ({', '.join('?' for _ in _COLUMNS)})",
        (
            job.id,
            job.owner_id,
            job.kind,
            job.status.value,
            job.ref_kind,
            job.ref_id,
            job.error,
            _ts(job.created_at),
            None,
            None,
        ),
    )
    return job


def mark_running(con: sqlite3.Connection, job_id: str, now: datetime) -> None:
    con.execute(
        "UPDATE jobs SET status = ?, started_at = ? WHERE id = ?",
        (JobStatus.RUNNING.value, _ts(now), job_id),
    )


def mark_done(
    con: sqlite3.Connection,
    job_id: str,
    now: datetime,
    *,
    ref_kind: str | None = None,
    ref_id: str | None = None,
) -> None:
    """Done; a job that made something (a report) points at it through ref_kind/ref_id."""
    con.execute(
        "UPDATE jobs SET status = ?, finished_at = ?,"
        " ref_kind = COALESCE(?, ref_kind), ref_id = COALESCE(?, ref_id) WHERE id = ?",
        (JobStatus.DONE.value, _ts(now), ref_kind, ref_id, job_id),
    )


def mark_failed(con: sqlite3.Connection, job_id: str, now: datetime, error: str) -> None:
    con.execute(
        "UPDATE jobs SET status = ?, finished_at = ?, error = ? WHERE id = ?",
        (JobStatus.FAILED.value, _ts(now), error[:_ERROR_MAX_CHARS], job_id),
    )


def get_job(con: sqlite3.Connection, owner_id: str, job_id: str) -> JobRow | None:
    r = con.execute(
        f"SELECT {', '.join(_COLUMNS)} FROM jobs WHERE id = ? AND owner_id = ?",
        (job_id, owner_id),
    ).fetchone()
    return _row(r) if r is not None else None
