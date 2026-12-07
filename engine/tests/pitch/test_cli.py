"""WT-32: `glint pitch` makes a plain pitch from the latest stored report."""

import logging
from collections.abc import Iterator
from io import BytesIO
from pathlib import Path

import pytest
from pptx import Presentation
from rich.console import Console
from typer.testing import CliRunner

from glint.cli import app
from glint.pitch import cli as pitch_cli
from glint.research import cli as research_cli
from tests.research.test_api_cli import BUILD, TICKER, point_at, write_suite_build

runner = CliRunner()


@pytest.fixture(autouse=True)
def restore_glint_logging() -> Iterator[None]:
    """The commands call configure_logging(), which stops "glint" records propagating; put the
    logger back so later tests that read the log still can."""
    logger = logging.getLogger("glint")
    saved = (list(logger.handlers), logger.propagate, logger.level)
    yield
    logger.handlers[:], logger.propagate, logger.level = saved[0], saved[1], saved[2]


@pytest.fixture
def cli_data(db_dir: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    write_suite_build(db_dir / "builds" / f"{BUILD}.duckdb")
    point_at(db_dir, BUILD)
    monkeypatch.setattr(research_cli, "console", Console(width=250))
    monkeypatch.setattr(pitch_cli, "console", Console(width=250, highlight=False))
    return db_dir


def test_pitch_needs_a_report_first(cli_data: Path) -> None:
    result = runner.invoke(app, ["pitch", TICKER])
    assert result.exit_code == 1
    assert f"glint research {TICKER}" in result.output


def test_pitch_prints_slides_and_writes_the_deck(cli_data: Path, tmp_path: Path) -> None:
    assert runner.invoke(app, ["research", TICKER, "--no-llm"]).exit_code == 0
    out = tmp_path / "deck.pptx"
    result = runner.invoke(app, ["pitch", TICKER, "--short", "--pptx", str(out)])
    assert result.exit_code == 0, result.output
    assert f"Short {TICKER}" in result.output and "No narrative:" in result.output
    assert "Thesis" in result.output and "Sizing" in result.output
    # Cover, the six sections with something to show (this build has a catalyst), sources.
    assert len(Presentation(BytesIO(out.read_bytes())).slides) == 8


def test_long_and_short_together_is_an_error(cli_data: Path) -> None:
    assert runner.invoke(app, ["pitch", TICKER, "--long", "--short"]).exit_code == 1
