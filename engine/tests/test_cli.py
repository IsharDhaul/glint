import pytest
from typer.testing import CliRunner

from glint.cli import app

runner = CliRunner()

SUB_APPS = [
    "fixtures", "ingest", "universe", "price", "financials", "metrics",
    "screen", "refresh", "serve", "audit", "smoke",
]  # fmt: skip

STUBS = [
    (["ingest", "sec"], "WT-01"),
    (["ingest", "prices", "--backfill", "5"], "WT-02"),
    (["universe", "--summary"], "WT-01"),
    (["universe", "AAPL"], "WT-01"),
    (["price", "AAPL"], "WT-02"),
    (["financials", "AAPL", "--basis", "ttm"], "WT-03"),
    (["metrics", "AAPL"], "WT-06"),
    (["screen", "magic-formula"], "WT-04"),
    (["refresh", "--no-download"], "WT-07"),
    (["serve"], "WT-08"),
    (["audit"], "WT-06"),
    (["smoke"], "WT-09"),
]


def test_help_lists_all_sub_apps() -> None:
    result = runner.invoke(app, ["--help"])
    assert result.exit_code == 0
    for name in SUB_APPS:
        assert name in result.output, name


@pytest.mark.parametrize(("args", "worktree"), STUBS)
def test_stubs_exit_2_and_name_their_worktree(args: list[str], worktree: str) -> None:
    result = runner.invoke(app, args)
    assert result.exit_code == 2, result.output
    assert f"not implemented yet ({worktree})" in result.output
