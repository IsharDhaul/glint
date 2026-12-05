"""`glint calls synth`: writes the corpus, labels it fictional, refuses a name that a real company
in the current build carries."""

from datetime import UTC, datetime
from pathlib import Path

import duckdb
import pytest
from typer.testing import CliRunner

import glint.calls.cli
from glint.calls import corpus as corpus_io
from glint.cli import app
from glint.contracts.db import DB_SCHEMA_VERSION, CurrentPointer

runner = CliRunner()


@pytest.fixture(autouse=True)
def _no_logging_setup(monkeypatch: pytest.MonkeyPatch) -> None:
    """configure_logging would bind the glint logger to CliRunner's (soon closed) stderr."""
    monkeypatch.setattr(glint.calls.cli, "configure_logging", lambda: None)


def _fake_build(
    db_dir: Path, names: list[tuple[str, list[str]]], *, synthetic: bool = False
) -> None:
    (db_dir / "builds").mkdir(parents=True, exist_ok=True)
    with duckdb.connect(str(db_dir / "builds" / "b1.duckdb")) as con:
        con.execute("CREATE TABLE companies (name VARCHAR, tickers VARCHAR[])")
        con.executemany("INSERT INTO companies VALUES (?, ?)", names)
    pointer = CurrentPointer(
        build_id="b1",
        path="builds/b1.duckdb",
        db_schema_version=DB_SCHEMA_VERSION,
        synthetic=synthetic,
        created_at=datetime(2026, 1, 2, tzinfo=UTC),
    )
    (db_dir / "current.json").write_text(pointer.model_dump_json())


def test_synth_writes_the_corpus_under_raw(db_dir: Path) -> None:
    result = runner.invoke(app, ["calls", "synth", "--seed", "7"])
    assert result.exit_code == 0, result.output
    assert "FICTIONAL" in result.output
    assert "wrote 96 calls" in result.output
    assert "no real build current" in result.output
    out = db_dir.parent / "raw" / "calls" / "fictional"
    assert corpus_io.load(out).manifest.seed == 7


def test_synth_twice_prints_the_same_digest(db_dir: Path) -> None:
    first = runner.invoke(app, ["calls", "synth", "--seed", "7"]).output
    second = runner.invoke(app, ["calls", "synth", "--seed", "7"]).output
    digest = [line for line in first.splitlines() if line.startswith("sha256 ")]
    assert digest and digest == [line for line in second.splitlines() if line.startswith("sha256 ")]


def test_synth_checks_names_against_the_current_build(db_dir: Path) -> None:
    _fake_build(db_dir, [("Apple Inc.", ["AAPL"]), ("Kestavon Power Corp", ["KSTV"])])
    result = runner.invoke(app, ["calls", "synth"])
    assert result.exit_code == 1
    assert "Kestavon" in result.output and "refusing to write" in result.output
    assert not (db_dir.parent / "raw" / "calls" / "fictional").exists()


def test_synth_passes_a_clean_build(db_dir: Path) -> None:
    _fake_build(db_dir, [("Apple Inc.", ["AAPL"])])
    result = runner.invoke(app, ["calls", "synth"])
    assert result.exit_code == 0, result.output
    assert "checked the cast against 1 companies in build b1" in result.output


def test_synth_skips_the_check_against_a_synthetic_build(db_dir: Path) -> None:
    """Synthetic names are invented too: a clash with one proves nothing and blocks nothing."""
    _fake_build(db_dir, [("Kestavon Power Corp", ["KSTV"])], synthetic=True)
    result = runner.invoke(app, ["calls", "synth"])
    assert result.exit_code == 0, result.output
    assert "no real build current" in result.output
