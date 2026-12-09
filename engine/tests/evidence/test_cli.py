"""`glint evidence TICKER --since DATE [--json] [--no-llm]` (WT-65 step 6)."""

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

import glint.evidence.cli as ecli
from glint.cli import app
from glint.core.paths import Paths
from glint.core.settings import Settings
from glint.evidence.availability import Calendar
from glint.evidence.config import load_config
from glint.llm.client import Gateway
from tests.evidence.conftest import replay_gateway

runner = CliRunner()
CFG = load_config()


@pytest.fixture
def cli_env(
    monkeypatch: pytest.MonkeyPatch, settings: Settings, evidence_paths: Paths, calendar: Calendar
) -> Settings:
    monkeypatch.setattr(ecli, "get_settings", lambda: settings)

    def fixed_calendar(_paths: Paths) -> Calendar:
        return calendar

    monkeypatch.setattr(ecli, "session_calendar", fixed_calendar)
    monkeypatch.setattr(ecli, "configure_logging", lambda: None)
    return settings


def test_json_report_without_a_model(cli_env: Settings) -> None:
    result = runner.invoke(app, ["evidence", "ADBE", "--since", "2026-09-01", "--json", "--no-llm"])
    assert result.exit_code == 0, result.output
    r = json.loads(result.output)
    assert r["ticker"] == "ADBE" and r["since"] == "2026-09-01" and r["complete"] is True
    kinds = [i["kind"] for i in r["items"]]
    assert kinds.count("filing") == 3 and kinds.count("press_release") == 2
    assert "guidance" not in kinds
    assert {lr["status"] for lr in r["labels"]} == {"not_run"}
    first = r["items"][0]
    assert set(first) >= {
        "id",
        "kind",
        "accession",
        "available_from",
        "availability",
        "text",
        "label",
        "accepted_at",
    }


def test_terminal_report_with_replayed_labels(
    cli_env: Settings, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    def replay(*_a: object, **_k: object) -> Gateway:
        return replay_gateway(tmp_path / "llm")

    monkeypatch.setattr(ecli, "open_gateway", replay)
    result = runner.invoke(app, ["evidence", "ADBE", "--since", "2026-09-01"])
    assert result.exit_code == 0, result.output
    out = result.output
    assert "available from 2026-09-11" in out
    assert "guidance · raised" in out and "(model's label)" in out
    assert "press_release:0000796343-26-000147:adbeex991q326.htm:200-231" in out


def test_bad_date_and_unknown_ticker(cli_env: Settings) -> None:
    bad = runner.invoke(app, ["evidence", "ADBE", "--since", "Sept 1"])
    assert bad.exit_code == 2 and "not an ISO date" in bad.output
    unknown = runner.invoke(app, ["evidence", "ZZZZ", "--since", "2026-09-01", "--no-llm"])
    assert unknown.exit_code == 1 and "ZZZZ" in unknown.output


def test_session_calendar_without_a_build_is_an_error(settings: Settings) -> None:
    """The calendar comes from the current build (the broker's PriceBook); none, no guessing."""
    from glint.core.errors import GlintError  # noqa: PLC0415

    paths = Paths.from_settings(settings)
    try:
        ecli.session_calendar(paths)
    except GlintError as exc:
        assert "no build yet" in exc.message
        return
    raise AssertionError("a calendar was made without a build")
