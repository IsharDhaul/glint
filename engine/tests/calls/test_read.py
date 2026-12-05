"""Stress reads: what a read carries, how it is stored (PLAN.md §4.6 rule 2: the database refuses
to attach a fictional call to a CIK), `glint calls read`, and the web mocks."""

import json
import sqlite3
from pathlib import Path

import orjson
import pytest
from typer.testing import CliRunner

import glint.calls.cli
from glint.calls import corpus as corpus_io
from glint.calls.corpus import Corpus
from glint.calls.generator import generate
from glint.calls.mock import MOCK_COMPANIES, MOCK_FILES, export_mocks
from glint.calls.read import (
    CorpusCache,
    CorpusUnreadableError,
    FictionalReadError,
    default_detector,
    save_read,
    stress_read,
)
from glint.cli import app
from glint.contracts.calls import StressRead, StressResponse
from glint.contracts.config import load_stress
from glint.user.db import UserDatabase, new_id, now_utc

runner = CliRunner()


@pytest.fixture(autouse=True)
def _no_logging_setup(monkeypatch: pytest.MonkeyPatch) -> None:
    """configure_logging would bind the glint logger to CliRunner's (soon closed) stderr."""
    monkeypatch.setattr(glint.calls.cli, "configure_logging", lambda: None)


@pytest.fixture
def read(corpus: Corpus) -> StressRead:
    call = corpus.calls["fict-03-2026q3"]
    return stress_read(call, corpus.company_calls("fict-03"), default_detector())


@pytest.fixture
def user_db(tmp_path: Path) -> tuple[sqlite3.Connection, str]:
    db = UserDatabase(tmp_path / "user.sqlite")
    owner = db.ensure()
    return db.connect(), owner.id


def test_a_read_is_fictional_invisible_to_agents_and_versioned(read: StressRead) -> None:
    assert read.fictional is True
    assert read.agent_visible is False
    assert load_stress().agent_visible is False
    assert read.history_calls == 7
    assert read.non_answer_rate is None and read.questions == []
    assert read.detector_version == default_detector().version
    assert len(read.features) == 18  # 6 features × (prepared, Q&A, Q&A − prepared)
    assert {e.feature for e in read.evidence} <= {
        "hedging", "uncertainty", "positive", "negative", "deflection",
    }  # fmt: skip


def test_save_stores_a_fictional_read_without_a_cik(
    read: StressRead, user_db: tuple[sqlite3.Connection, str]
) -> None:
    con, owner = user_db
    rid = save_read(con, owner, read)
    row = con.execute(
        "SELECT call_id, cik, fictional, detector_version, features_json, evidence_json"
        " FROM stress_reads WHERE id = ?",
        [rid],
    ).fetchone()
    assert tuple(row[:4]) == ("fict-03-2026q3", None, 1, read.detector_version)
    assert len(json.loads(row[4])) == 18
    assert len(json.loads(row[5])) == len(read.evidence)


def test_save_refuses_a_read_about_a_real_call(
    read: StressRead, user_db: tuple[sqlite3.Connection, str]
) -> None:
    con, owner = user_db
    with pytest.raises(FictionalReadError):
        save_read(con, owner, read.model_copy(update={"call_id": "ADBE-2026q3"}))


def _insert(
    con: sqlite3.Connection, owner: str, call_id: str, cik: str | None, fictional: int
) -> None:
    con.execute(
        "INSERT INTO stress_reads (id, owner_id, call_id, cik, fictional, detector_version,"
        " features_json, evidence_json, created_at) VALUES (?, ?, ?, ?, ?, 'v', '[]', '[]', ?)",
        [new_id(), owner, call_id, cik, fictional, now_utc()],
    )


def test_the_database_refuses_a_fictional_call_with_a_cik(
    user_db: tuple[sqlite3.Connection, str],
) -> None:
    con, owner = user_db
    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        _insert(con, owner, "fict-03-2026q3", "0000320193", 1)


def test_the_database_refuses_a_fict_id_marked_real(
    user_db: tuple[sqlite3.Connection, str],
) -> None:
    con, owner = user_db
    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        _insert(con, owner, "fict-03-2026q3", None, 0)
    with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
        _insert(con, owner, "fict-03-2026q3", "0000320193", 0)
    _insert(con, owner, "fict-03-2026q3", None, 1)  # the one allowed shape


def test_cli_read_prints_a_labelled_read_and_saves_it(db_dir: Path, corpus_dir: Path) -> None:
    result = runner.invoke(app, ["calls", "read", "fict-02-2026q3", "--from", str(corpus_dir)])
    assert result.exit_code == 0, result.output
    out = result.output
    assert out.startswith("FICTIONAL · Brantholt Foods (fict-02) · 2026Q3 call")
    assert "agents never see it" in out
    assert "history: 7 earlier calls" in out
    for name in ("hedging", "uncertainty", "positive", "negative", "tone_net", "deflection"):
        assert f"\n{name} " in out
    assert "saved stress read" in out
    con = UserDatabase(db_dir / "user.sqlite").connect()
    rows = con.execute("SELECT call_id, cik, fictional FROM stress_reads").fetchall()
    assert [tuple(r) for r in rows] == [("fict-02-2026q3", None, 1)]


def test_cli_read_early_call_says_not_enough_history(db_dir: Path, corpus_dir: Path) -> None:
    result = runner.invoke(
        app, ["calls", "read", "fict-02-2025q2", "--from", str(corpus_dir), "--no-save"]
    )
    assert result.exit_code == 0, result.output
    assert "INSUFFICIENT_HISTORY: Not enough history: 2 earlier calls, 4 needed" in result.output
    assert "saved" not in result.output


@pytest.mark.parametrize("bad", ["ADBE", "0000796343", "adbe-2026q3"])
def test_cli_read_refuses_a_real_company(db_dir: Path, bad: str) -> None:
    result = runner.invoke(app, ["calls", "read", bad])
    assert result.exit_code == 1
    assert "no transcript source for real companies" in result.output


def test_cli_read_without_a_corpus_says_how(db_dir: Path) -> None:
    result = runner.invoke(app, ["calls", "read", "fict-03-2026q3"])
    assert result.exit_code == 1
    assert "glint calls synth" in result.output


def test_mocks_are_api_bodies_and_stable(tmp_path: Path, corpus: Corpus) -> None:
    a, b = tmp_path / "a", tmp_path / "b"
    export_mocks(a, "synthetic")
    export_mocks(b, "synthetic")
    for name in MOCK_FILES:
        assert (a / name).read_bytes() == (b / name).read_bytes()
    listing = orjson.loads((a / "calls.json").read_bytes())
    assert len(listing["calls"]) == 96 and all(c["fictional"] for c in listing["calls"])
    stress = orjson.loads((a / "calls_stress.json").read_bytes())
    detail = orjson.loads((a / "calls_detail.json").read_bytes())
    assert (
        set(stress)
        == set(detail)
        == {cid for cid in corpus.calls if cid.rsplit("-", 1)[0] in MOCK_COMPANIES}
    )
    for body in stress.values():
        read = StressResponse.model_validate(body).read
        assert read.fictional is True and read.agent_visible is False
    kinds = {corpus.labels[cid].stress_call for cid in stress}
    assert kinds == {True, False}  # one stressed company, one control
    companies = {e.id: e for e in corpus.manifest.companies}
    assert companies["fict-02"].stress_quarter is not None
    assert companies["fict-03"].stress_quarter is None


def test_the_corpus_on_disk_is_what_the_mocks_describe(corpus_dir: Path) -> None:
    assert corpus_io.load(corpus_dir).manifest.seed == 7


def test_cache_keeps_the_last_good_corpus_while_a_rewrite_breaks_it(tmp_path: Path) -> None:
    out = tmp_path / "fictional"
    corpus_io.write(generate(7), out)
    cache = CorpusCache()
    good = cache.get(out)
    assert good is not None
    (out / "calls" / "fict-01-2024q4.json").unlink()  # as if mid-swap
    (out / "manifest.json").touch()  # the manifest looks new
    assert cache.get(out) is good
    with pytest.raises(CorpusUnreadableError):
        CorpusCache().get(out)  # no earlier corpus to fall back on


def test_cli_read_prints_every_null_reason(db_dir: Path, tmp_path: Path) -> None:
    """A call whose management says nothing in either section: both MISSING_INPUT reasons."""
    corpus = generate(7)
    call = corpus.calls["fict-03-2026q3"]
    management = {p.name for p in call.participants if p.side == "management"}
    silent = [s for s in call.segments if s.speaker not in management]
    silent = [s.model_copy(update={"order": i}) for i, s in enumerate(silent)]
    corpus.calls[call.id] = call.model_copy(update={"segments": silent})
    out = tmp_path / "fictional"
    corpus_io.write(corpus, out)
    result = runner.invoke(app, ["calls", "read", call.id, "--from", str(out), "--no-save"])
    assert result.exit_code == 0, result.output
    assert "MISSING_INPUT: No management words in prepared remarks" in result.output
    assert "MISSING_INPUT: No management words in Q&A" in result.output
