"""`glint metrics TICKER [--explain id]` against a build written from the fixtures."""

from pathlib import Path

from typer.testing import CliRunner

from glint.cli import app

runner = CliRunner()


def test_company_table(build: Path) -> None:
    r = runner.invoke(app, ["metrics", "JPM", "--db", str(build), "--category", "valuation"],
                      env={"COLUMNS": "200"})  # fmt: skip
    assert r.exit_code == 0, r.output
    assert "JPMORGAN" in r.output.upper()
    assert "NOT_APPLICABLE_SECTOR" in r.output  # EV metrics for a bank
    assert "gross_margin" not in r.output  # --category valuation only


def test_explain_lists_inputs_with_sources(build: Path) -> None:
    r = runner.invoke(app, ["metrics", "AAPL", "--explain", "operating_margin", "--db", str(build)],
                      env={"COLUMNS": "220"})  # fmt: skip
    assert r.exit_code == 0, r.output
    assert "Formula:" in r.output and "operating_income_ttm" in r.output
    assert "revenue_ttm" in r.output and "Result:" in r.output
    assert "stored snapshot value differs" not in r.output


def test_explain_eps_shares_come_from_filings(build: Path) -> None:
    r = runner.invoke(app, ["metrics", "AAPL", "--explain", "eps_growth_yoy", "--db", str(build)],
                      env={"COLUMNS": "240"})  # fmt: skip
    assert r.exit_code == 0, r.output
    share_lines = [ln for ln in r.output.splitlines() if "diluted_shares" in ln]
    assert share_lines and not any("price_stats" in ln for ln in share_lines)
    assert any("WeightedAverageNumberOfDilutedSharesOutstanding" in ln for ln in share_lines)


def test_unknown_ticker_and_metric(build: Path) -> None:
    assert runner.invoke(app, ["metrics", "ZZZZ", "--db", str(build)]).exit_code == 1
    r = runner.invoke(app, ["metrics", "AAPL", "--explain", "nope", "--db", str(build)])
    assert r.exit_code == 2
