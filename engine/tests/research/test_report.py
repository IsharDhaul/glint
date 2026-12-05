"""Reports end to end on the suite's synthetic build, with replayed model answers (steps 3–5).

The recordings in `tests/fixtures/llm/research_suite_run/` were made live by
`glint llm record glint.research.suite:run`; `make_report` here sends exactly those requests.
"""

import itertools
import sqlite3
from collections.abc import Iterator
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

import duckdb
import pytest

from glint.contracts.config import load_valuation
from glint.contracts.enums import LlmMode, ReportMode
from glint.contracts.metrics import load_registry
from glint.llm.client import Gateway
from glint.llm.config import GatewayConfig
from glint.llm.gateway import recordings_dir
from glint.llm.transport import ReplayTransport
from glint.research.claims import unresolved
from glint.research.narrative import SECTIONS
from glint.research.service import Made, make_report
from glint.research.store import get_digest, get_narrative, get_report, latest_report
from glint.research.suite import BUILD_ID, SUITE, synthetic_tickers, write_suite_build
from glint.user.db import UserDatabase
from tests.conftest import make_settings

NOW = datetime(2026, 12, 5, 12, 0, tzinfo=UTC)


@pytest.fixture(scope="module")
def suite_db(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, str]:
    path = tmp_path_factory.mktemp("suite") / "suite.duckdb"
    return path, write_suite_build(path)


@pytest.fixture
def cur(suite_db: tuple[Path, str]) -> Iterator[duckdb.DuckDBPyConnection]:
    con = duckdb.connect(str(suite_db[0]), read_only=True)
    yield con
    con.close()


@pytest.fixture
def user_db(tmp_path: Path) -> UserDatabase:
    db = UserDatabase(tmp_path / "data" / "user.sqlite")
    db.ensure()
    return db


def config(tmp_path: Path, **changes: object) -> GatewayConfig:
    s = make_settings(
        db_dir=tmp_path / "data",
        raw_dir=tmp_path / "raw",
        llm_cache_dir=tmp_path / "llm-cache",
        llm_mode=LlmMode.REPLAY.value,
    )
    return replace(GatewayConfig.resolve(s), **changes)  # type: ignore[arg-type]


def replay_gateway(tmp_path: Path, user_db: UserDatabase, **changes: object) -> Gateway:
    return Gateway(
        config(tmp_path, **changes),
        ReplayTransport(recordings_dir(SUITE)),
        user_db,
        clock=lambda: NOW,
    )


def report(
    cur: duckdb.DuckDBPyConnection,
    suite_db: tuple[Path, str],
    user_db: UserDatabase,
    gateway: Gateway | None,
    *,
    no_llm: bool = False,
    at: datetime = NOW,
) -> Made:
    known = synthetic_tickers(suite_db[0])
    ids = itertools.count()
    return make_report(
        cur,
        suite_db[1],
        registry=load_registry(treat_all_as_live=True),
        build_id=BUILD_ID,
        valuation=load_valuation(),
        filing=None,
        filing_null_reason="synthetic build: no filing text",
        user_db=user_db,
        gateway=gateway,
        tickers=lambda t: t in known,
        no_llm=no_llm,
        clock=lambda: at,
        make_id=lambda: f"{at:%H%M%S}-{next(ids):04d}",
    )


def _con(user_db: UserDatabase) -> sqlite3.Connection:
    return user_db.connect()


def test_every_number_in_a_stored_report_resolves_to_a_claim(
    cur: duckdb.DuckDBPyConnection,
    suite_db: tuple[Path, str],
    user_db: UserDatabase,
    tmp_path: Path,
) -> None:
    made = report(cur, suite_db, user_db, replay_gateway(tmp_path, user_db))
    owner = user_db.ensure().id
    con = _con(user_db)
    try:
        stored = get_report(con, owner, made.report.id)
        digest = get_digest(con, owner, made.report.id)
    finally:
        con.close()
    assert stored is not None and digest is not None
    assert stored.mode is ReportMode.FULL and stored.plain_reason is None
    assert [s.key for s in stored.sections] == [k for k, _ in SECTIONS]
    assert all(s.text for s in stored.sections), "every recorded section passed grounding"

    claims = {c.key: c for c in stored.claims}
    ids = {c.id for c in stored.claims}
    # Every figure in the digest with a value is a claim, with the same value and source…
    for f in digest.figures():
        if f.value is None:
            assert f.key not in claims
            continue
        c = claims[f.key]
        assert (c.value, c.unit, c.accession, c.period_end, c.build_id) == (
            f.value,
            f.unit,
            f.accession,
            f.period_end,
            BUILD_ID,
        )
    assert len(claims) == sum(1 for f in digest.figures() if f.value is not None)
    # …every figure in the prose resolves to one of them (or a provenance date or quote)…
    for s in stored.sections:
        assert s.text is not None
        assert unresolved(s.text, digest) == [], (s.key, s.text)
        assert set(s.claim_ids) <= ids
    # …and the numbers section really cites figures.
    numbers = next(s for s in stored.sections if s.key == "numbers")
    assert numbers.claim_ids


def test_reports_are_immutable_versions(
    cur: duckdb.DuckDBPyConnection,
    suite_db: tuple[Path, str],
    user_db: UserDatabase,
) -> None:
    first = report(cur, suite_db, user_db, None, no_llm=True, at=NOW)
    later = report(cur, suite_db, user_db, None, no_llm=True, at=NOW.replace(hour=13))
    owner = user_db.ensure().id
    con = _con(user_db)
    try:
        latest = latest_report(con, owner, first.report.ticker)
        old = get_report(con, owner, first.report.id)
        with pytest.raises(sqlite3.IntegrityError, match="insert-only"):
            con.execute("UPDATE research_reports SET mode = 'full'")
        with pytest.raises(sqlite3.IntegrityError, match="insert-only"):
            con.execute("DELETE FROM claims")
    finally:
        con.close()
    assert latest is not None and latest.id == later.report.id
    assert old is not None and old == first.report
    assert old.build_id == BUILD_ID and old.accessions == first.digest.accessions()


def test_without_a_key_the_report_is_whole_apart_from_the_narrative(
    cur: duckdb.DuckDBPyConnection,
    suite_db: tuple[Path, str],
    user_db: UserDatabase,
    tmp_path: Path,
) -> None:
    no_key = Gateway(config(tmp_path), None, user_db, clock=lambda: NOW)
    made = report(cur, suite_db, user_db, no_key)
    r = made.report
    assert r.mode is ReportMode.PLAIN and r.prompt_version is None
    assert r.plain_reason is not None and "ANTHROPIC_API_KEY" in r.plain_reason
    assert all(s.text is None for s in r.sections)
    assert len(r.sections) == len(SECTIONS)
    # Every claim is there, as in a full report.
    assert len(r.claims) == sum(1 for f in made.digest.figures() if f.value is not None)
    assert all(s.claim_ids for s in r.sections if s.key in {"numbers", "valuation"})
    con = _con(user_db)
    try:
        calls = con.execute("SELECT count(*) FROM llm_calls").fetchone()
    finally:
        con.close()
    assert calls is not None and calls[0] == 0, "nothing was sent, nothing was metered"


def test_spent_budget_gives_the_plain_report_and_says_which(
    cur: duckdb.DuckDBPyConnection,
    suite_db: tuple[Path, str],
    user_db: UserDatabase,
    tmp_path: Path,
) -> None:
    gw = replay_gateway(tmp_path, user_db, monthly_budget_usd=0.0)
    made = report(cur, suite_db, user_db, gw)
    assert made.report.mode is ReportMode.PLAIN
    assert made.report.plain_reason is not None
    assert "month's model budget is spent" in made.report.plain_reason
    assert len(made.narrative.completions) == 1, "after the first refusal, nothing else is asked"


def test_no_llm_says_so(
    cur: duckdb.DuckDBPyConnection, suite_db: tuple[Path, str], user_db: UserDatabase
) -> None:
    r = report(cur, suite_db, user_db, None, no_llm=True).report
    assert r.mode is ReportMode.PLAIN
    assert r.plain_reason is not None and "--no-llm" in r.plain_reason


def test_cost_per_report_is_logged_and_stored(
    cur: duckdb.DuckDBPyConnection,
    suite_db: tuple[Path, str],
    user_db: UserDatabase,
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    made = report(cur, suite_db, user_db, replay_gateway(tmp_path, user_db))
    owner = user_db.ensure().id
    con = _con(user_db)
    try:
        narrative = get_narrative(con, owner, made.report.id)
        metered = con.execute(
            "SELECT count(*), sum(cost_usd) FROM llm_calls"
            " WHERE ref_kind = 'research_report' AND ref_id = ?",
            [made.report.id],
        ).fetchone()
    finally:
        con.close()
    assert narrative is not None and metered is not None
    assert metered[0] == len(SECTIONS)
    assert narrative.cost_usd == pytest.approx(metered[1]) and metered[1] > 0
    assert made.narrative.cost_usd == pytest.approx(metered[1])
