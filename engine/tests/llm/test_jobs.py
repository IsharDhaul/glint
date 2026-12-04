"""Jobs: the runner moves a row queued → running → done|failed; GET /api/jobs/{id} reads it."""

# Starlette's TestClient is untyped without the optional httpx2 package.
# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false
import threading
from collections.abc import Iterator
from contextlib import closing
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from glint.api.app import create_app
from glint.contracts.enums import JobStatus
from glint.jobs.runner import JobOutput, JobRunner, runner_for
from glint.jobs.store import create_job, get_job
from glint.user.db import UserDatabase
from tests.llm.conftest import NOW


@pytest.fixture
def runner(user_db: UserDatabase) -> Iterator[JobRunner]:
    r = JobRunner(user_db, clock=lambda: NOW)
    yield r
    r.shutdown()


def test_a_job_runs_to_done_and_points_at_what_it_made(runner: JobRunner) -> None:
    job = runner.submit("research_report", lambda: JobOutput("research_report", "r-42"))
    assert job.status is JobStatus.QUEUED
    done = runner.wait(job.id, timeout=5)
    assert done.status is JobStatus.DONE and done.error is None
    assert (done.ref_kind, done.ref_id) == ("research_report", "r-42")
    assert done.started_at == NOW and done.finished_at == NOW


def test_a_failing_job_records_its_error(runner: JobRunner) -> None:
    def boom() -> None:
        raise RuntimeError("model unavailable")

    job = runner.submit("research_report", boom, ref_kind="ticker", ref_id="ADBE")
    failed = runner.wait(job.id, timeout=5)
    assert failed.status is JobStatus.FAILED
    assert failed.error == "RuntimeError: model unavailable"
    assert (failed.ref_kind, failed.ref_id) == ("ticker", "ADBE")  # kept on failure


def test_a_job_is_running_while_its_function_runs(runner: JobRunner, user_db: UserDatabase) -> None:
    started, release = threading.Event(), threading.Event()

    def slow() -> None:
        started.set()
        release.wait(5)

    job = runner.submit("slow", slow)
    assert started.wait(5)
    with closing(user_db.connect()) as con:
        row = get_job(con, user_db.ensure().id, job.id)
    assert row is not None and row.status is JobStatus.RUNNING
    release.set()
    assert runner.wait(job.id, timeout=5).status is JobStatus.DONE


def test_jobs_are_scoped_by_owner(user_db: UserDatabase) -> None:
    owner = user_db.ensure().id
    with closing(user_db.connect()) as con:
        job = create_job(con, owner_id=owner, kind="k", now=NOW)
        assert get_job(con, owner, job.id) is not None
        assert get_job(con, "someone-else", job.id) is None


def test_one_runner_per_database(tmp_path: Path) -> None:
    a = UserDatabase(tmp_path / "a.sqlite")
    assert runner_for(a) is runner_for(UserDatabase(tmp_path / "a.sqlite"))
    assert runner_for(a) is not runner_for(UserDatabase(tmp_path / "b.sqlite"))


# --- GET /api/jobs/{id} -----------------------------------------------------------------------


@pytest.fixture
def api(db_dir: Path) -> Iterator[tuple[TestClient, UserDatabase]]:
    db = UserDatabase(db_dir / "user.sqlite")
    with TestClient(create_app(user_db=db)) as client:
        yield client, db


def test_get_job_returns_its_status(api: tuple[TestClient, UserDatabase]) -> None:
    client, db = api
    with closing(db.connect()) as con:
        job = create_job(con, owner_id=db.ensure().id, kind="research_report", now=NOW)
    r = client.get(f"/api/jobs/{job.id}")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["build_id"] is None
    assert body["job"] == {
        "id": job.id,
        "kind": "research_report",
        "status": "queued",
        "ref_kind": None,
        "ref_id": None,
        "error": None,
        "created_at": "2026-12-04T12:00:00Z",
        "started_at": None,
        "finished_at": None,
    }


def test_unknown_job_is_404(api: tuple[TestClient, UserDatabase]) -> None:
    client, _ = api
    r = client.get("/api/jobs/nope")
    assert r.status_code == 404
    assert r.json()["error"] == "NOT_FOUND"


def test_jobs_route_is_in_openapi() -> None:
    spec = create_app().openapi()["paths"]
    assert "get" in spec["/api/jobs/{job_id}"]
