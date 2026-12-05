"""`/api/research…` (WT-29): research reports where every number is a sourced claim.

- `GET /api/research/{ticker}`: the owner's latest stored report on the ticker (null if none).
- `GET /api/research/reports/{id}`: one stored version, as it was written.
- `POST /api/research/{ticker}`: makes a new report on the current build in a background job
  (202 with the job; poll `GET /api/jobs/{id}`, whose `ref_id` is then the report's id).

Reports are immutable versions in `user.sqlite` (insert-only). A report without a model, or with
the budget spent, is the plain report and says why (`plain_reason`).
"""

import sqlite3
from contextlib import closing

from fastapi import APIRouter

from glint.api.build import Build
from glint.api.deps import CurrentBuild
from glint.api.errors import ApiError
from glint.api.owner import CurrentOwner, UserDb
from glint.api.search import SearchIndex
from glint.contracts.api import ErrorCode
from glint.contracts.llm import Job
from glint.contracts.research import ResearchJobResponse, ResearchRequest, ResearchResponse
from glint.core.paths import Paths
from glint.core.settings import get_settings
from glint.jobs.runner import JobOutput, runner_for
from glint.llm.client import Gateway
from glint.llm.gateway import open_gateway
from glint.research.service import FilingFn, read_filing, report_on_build
from glint.research.store import get_report as read_report
from glint.research.store import latest_report
from glint.user.db import UserDatabase, UserDbError

router = APIRouter(tags=["research"])

JOB_KIND = "research_report"


def make_gateway(user_db: UserDatabase) -> Gateway:
    """The gateway a report job uses (tests replace it with a replaying one)."""
    return open_gateway(get_settings(), user_db=user_db)


filing_text: FilingFn = read_filing  # tests replace it: no network in tests


def _index(build: Build) -> SearchIndex:
    return build.cached("search", lambda b: SearchIndex.from_connection(b.cursor()))


def _company(build: Build, ticker: str) -> tuple[str, str]:
    """(CIK, the ticker as stored) for any of a company's tickers; 404 if none."""
    found = _index(build).lookup(ticker.strip().upper())
    if found is None:
        raise ApiError(404, ErrorCode.UNKNOWN_TICKER, f"No company with ticker {ticker!r}")
    return found[0].cik, found[1]


def _user_db_error(exc: Exception) -> ApiError:
    return ApiError(503, ErrorCode.USER_DB_UNAVAILABLE, f"user database: {exc}")


@router.get("/api/research/reports/{report_id}")
def get_report(report_id: str, owner: CurrentOwner, db: UserDb) -> ResearchResponse:
    # 404 for an unknown id and for another owner's report alike. A stored report keeps the build
    # it was written on, so `build_id` is that build, not the one being served now.
    try:
        with closing(db.connect()) as con:
            report = read_report(con, owner.id, report_id)
    except (sqlite3.Error, UserDbError) as exc:
        raise _user_db_error(exc) from exc
    if report is None:
        raise ApiError(404, ErrorCode.NOT_FOUND, f"No research report {report_id!r}")
    return ResearchResponse(build_id=report.build_id, report=report)


@router.get("/api/research/{ticker}")
def get_latest_report(
    ticker: str, build: CurrentBuild, owner: CurrentOwner, db: UserDb
) -> ResearchResponse:
    cik, _ = _company(build, ticker)
    try:
        with closing(db.connect()) as con:
            report = latest_report(con, owner.id, cik)
    except (sqlite3.Error, UserDbError) as exc:
        raise _user_db_error(exc) from exc
    return ResearchResponse(build_id=report.build_id if report else build.build_id, report=report)


@router.post("/api/research/{ticker}", status_code=202)
def generate_report(
    ticker: str, body: ResearchRequest, build: CurrentBuild, owner: CurrentOwner, db: UserDb
) -> ResearchJobResponse:
    _, symbol = _company(build, ticker)
    paths = Paths.from_settings()

    def run() -> JobOutput:
        gateway = None if body.no_llm else make_gateway(db)
        with closing(build.cursor()) as cur:  # its own cursor: the job runs on a worker thread
            made = report_on_build(
                cur, symbol, build_id=build.build_id, synthetic=build.synthetic,
                index=_index(build), paths=paths, user_db=db, gateway=gateway,
                no_llm=body.no_llm, filing=filing_text,
            )  # fmt: skip
        return JobOutput(ref_kind="research_report", ref_id=made.report.id)

    try:
        row = runner_for(db).submit(JOB_KIND, run)
    except (sqlite3.Error, UserDbError) as exc:
        raise _user_db_error(exc) from exc
    assert row.owner_id == owner.id
    return ResearchJobResponse(
        build_id=build.build_id, job=Job.model_validate(row.model_dump(exclude={"owner_id"}))
    )
