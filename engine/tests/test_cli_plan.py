"""`glint --help` lists every PLAN.md command, and each stub says which worktree builds it."""

import re

import pytest
from typer.testing import CliRunner

from glint.cli import app
from glint.core.cli_stub import STUB_EXIT_CODE

runner = CliRunner()

PLAN_SUB_APPS = {
    "user": "WT-12",
    "llm": "WT-21",
    "text": "WT-24",
    "valuation": "WT-25",
    "research": "WT-29",
    "calls": "WT-28",
    "pitch": "WT-32",
    "fund": "WT-26",
}

PLAN_COMMANDS: list[tuple[list[str], str]] = [
    (["user", "backup"], "WT-12"),
    (["llm", "usage"], "WT-21"),
    (["llm", "record", "agents"], "WT-21"),
    (["text", "AAPL"], "WT-24"),
    (["valuation", "ADBE", "--dcf", "growth=8", "discount=9", "terminal=3"], "WT-25"),
    (["research", "ADBE", "--no-llm"], "WT-29"),
    (["calls", "synth", "--seed", "7"], "WT-28"),
    (["calls", "read", "fict-03-2026q3"], "WT-28"),
    (["calls", "eval"], "WT-30"),
    (["pitch", "ADBE", "--long", "--pptx", "out.pptx"], "WT-32"),
    (["fund", "init", "--capital", "1000000"], "WT-26"),
    (["fund", "nav"], "WT-26"),
    (["fund", "ledger", "--tail", "20"], "WT-26"),
    (["fund", "replay"], "WT-26"),
    (["fund", "run"], "WT-33"),
]


def test_help_lists_every_plan_sub_app_with_its_worktree() -> None:
    result = runner.invoke(app, ["--help"])
    assert result.exit_code == 0
    # Rich colours output on CI (GITHUB_ACTIONS) and wraps long help lines: strip the
    # escape codes, join the table into one string, then read each row.
    plain = re.sub(r"\x1b\[[0-9;]*m", "", result.output)
    flat = re.sub(r"[│\s]+", " ", plain)
    names = "|".join(PLAN_SUB_APPS)
    for name, worktree in PLAN_SUB_APPS.items():
        row = re.search(rf" {name} (.*?)(?= (?:{names}) [A-Z]|╰)", flat)
        assert row is not None, name
        assert f"planned: {worktree}" in row.group(1), row.group(1)


@pytest.mark.parametrize(("args", "worktree"), PLAN_COMMANDS)
def test_stub_command_names_its_worktree(args: list[str], worktree: str) -> None:
    result = runner.invoke(app, args)
    assert result.exit_code == STUB_EXIT_CODE, result.output
    assert f"not implemented yet ({worktree})" in result.output


@pytest.mark.parametrize(("args", "worktree"), PLAN_COMMANDS)
def test_stub_command_help_names_its_worktree(args: list[str], worktree: str) -> None:
    path = args[:2] if args[0] in {"user", "llm", "calls", "fund"} else args[:1]
    result = runner.invoke(app, [*path, "--help"], terminal_width=200)
    assert result.exit_code == 0
    assert f"planned: {worktree}" in result.output
