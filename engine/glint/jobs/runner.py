"""A small in-process job runner for anything that waits on a model (PLAN.md §4.1).

    job = runner_for(user_db).submit("research_report", lambda: make_report("ADBE"))
    # → 202 with job.id; the page polls GET /api/jobs/{id}

A job is a function run on a worker thread. It may return a `JobOutput` naming what it made (a
report's id), which the job's row then points at. An exception fails the job with its message;
it never escapes the thread. Status lives in the `jobs` table, so any process can read it.

One runner per user database per process (`runner_for`). Jobs don't survive the process: one
that was running when the process stopped stays `running` (docs/decisions/WT-21.md).
"""

import threading
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import closing
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from glint.contracts.user import JobRow
from glint.core.log import get_logger, log_event
from glint.jobs.store import create_job, get_job, mark_done, mark_failed, mark_running
from glint.user.db import UserDatabase

log = get_logger("glint.jobs")

MAX_WORKERS = 2  # model calls are I/O-bound; two at a time keeps one run from hogging the budget


@dataclass(frozen=True)
class JobOutput:
    ref_kind: str
    ref_id: str


JobFn = Callable[[], JobOutput | None]


class JobRunner:
    def __init__(
        self,
        user_db: UserDatabase,
        *,
        max_workers: int = MAX_WORKERS,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self.user_db = user_db
        self.clock = clock
        self._pool = ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="glint-job")
        self._futures: dict[str, Future[None]] = {}
        self._lock = threading.Lock()

    def submit(
        self,
        kind: str,
        fn: JobFn,
        *,
        ref_kind: str | None = None,
        ref_id: str | None = None,
    ) -> JobRow:
        owner = self.user_db.ensure()
        with closing(self.user_db.connect()) as con:
            job = create_job(
                con,
                owner_id=owner.id,
                kind=kind,
                now=self.clock(),
                ref_kind=ref_kind,
                ref_id=ref_id,
            )
        with self._lock:
            self._futures[job.id] = self._pool.submit(self._run, job.id, kind, fn)
        log_event(log, "job_queued", job=job.id, kind=kind)
        return job

    def _run(self, job_id: str, kind: str, fn: JobFn) -> None:
        try:
            self._run_and_record(job_id, kind, fn)
        except Exception as exc:  # the bookkeeping itself failed (e.g. SQLite busy past timeout)
            message = f"job bookkeeping failed: {type(exc).__name__}: {exc}"
            log_event(log, "job_bookkeeping_failed", job=job_id, kind=kind, error=message)
            try:
                with closing(self.user_db.connect()) as con:
                    mark_failed(con, job_id, self.clock(), message)
            except Exception as again:
                log_event(log, "job_unrecorded", job=job_id, kind=kind, error=str(again))

    def _run_and_record(self, job_id: str, kind: str, fn: JobFn) -> None:
        with closing(self.user_db.connect()) as con:
            mark_running(con, job_id, self.clock())
        try:
            out = fn()
        except Exception as exc:  # a job's failure is its row's error, never a dead thread
            message = f"{type(exc).__name__}: {exc}"
            with closing(self.user_db.connect()) as con:
                mark_failed(con, job_id, self.clock(), message)
            log_event(log, "job_failed", job=job_id, kind=kind, error=message)
            return
        with closing(self.user_db.connect()) as con:
            mark_done(
                con,
                job_id,
                self.clock(),
                ref_kind=out.ref_kind if out else None,
                ref_id=out.ref_id if out else None,
            )
        log_event(log, "job_done", job=job_id, kind=kind)

    def wait(self, job_id: str, timeout: float | None = None) -> JobRow:
        """Block until a job submitted here finishes (tests and the CLI), then return its row."""
        with self._lock:
            future = self._futures[job_id]
        future.result(timeout=timeout)
        owner = self.user_db.ensure()
        with closing(self.user_db.connect()) as con:
            job = get_job(con, owner.id, job_id)
        assert job is not None
        return job

    def shutdown(self, wait: bool = True) -> None:
        self._pool.shutdown(wait=wait)


_RUNNERS: dict[Path, JobRunner] = {}
_RUNNERS_LOCK = threading.Lock()


def runner_for(user_db: UserDatabase) -> JobRunner:
    """The process's runner for this user database, created on first use."""
    key = user_db.path.resolve()
    with _RUNNERS_LOCK:
        runner = _RUNNERS.get(key)
        if runner is None:
            runner = _RUNNERS[key] = JobRunner(user_db)
        return runner
