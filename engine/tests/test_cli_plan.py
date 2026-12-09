"""`glint --help` lists every PLAN.md command, and each stub says which worktree builds it."""

import re

import pytest
from typer.testing import CliRunner

from glint.cli import app
from glint.core.cli_stub import STUB_EXIT_CODE

runner = CliRunner()

# Every PLAN.md command has landed (the last, `glint pitch`, in WT-32: tests/pitch/). A command
# planned later goes back in these two: `glint evidence` (WT-65, docs/nebula/NEBULA.md).
PLAN_SUB_APPS: dict[str, str] = {"evidence": "WT-65"}

PLAN_COMMANDS: list[tuple[list[str], str]] = [(["evidence", "AAPL"], "WT-65")]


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
