"""`glint fund ledger`'s detail column for proposal, limit-check and decision events (WT-54
step 4): a scripted debate on the suite's synthetic build, then the ledger. Never real data."""

from pathlib import Path

import duckdb
import pytest
from rich.console import Console

from glint.cli import app
from glint.core.paths import Paths
from glint.fund import cli as fund_cli
from glint.user.db import UserDatabase
from tests.agents.conftest import ScriptedTransport
from tests.agents.test_api import BUILD, TICKER, claim_for, plant
from tests.agents.test_cli import cli_room, restore_glint_logging, runner

__all__ = ["cli_room", "restore_glint_logging"]  # fixtures, used by name


def _rows(output: str) -> dict[str, list[str]]:
    """Event name → the detail cells of its rows, from the ledger table."""
    rows: dict[str, list[str]] = {}
    for line in output.splitlines():
        cells = [c.strip() for c in line.split("│")]
        if len(cells) >= 6 and cells[1].isdigit():
            rows.setdefault(cells[3], []).append(cells[4])
    return rows


def test_ledger_describes_the_proposal_its_checks_and_the_decision(
    db_dir: Path, cli_room: ScriptedTransport, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(fund_cli, "console", Console(width=250))
    assert runner.invoke(app, ["fund", "init"]).exit_code == 0
    assert runner.invoke(app, ["research", TICKER, "--no-llm"]).exit_code == 0
    with duckdb.connect(str(db_dir / "builds" / f"{BUILD}.duckdb"), read_only=True) as con:
        cik = con.execute("SELECT cik FROM companies WHERE primary_ticker = ?", [TICKER]).fetchone()
    assert cik is not None
    plant(cli_room, claim_for(UserDatabase(Paths.from_settings().user_db), str(cik[0])))
    ran = runner.invoke(app, ["fund", "run", "--ticker", TICKER])
    assert ran.exit_code == 0, ran.output
    debate_id = ran.output.split("Debate ", 1)[1].split(" ")[0]
    ok = runner.invoke(app, ["fund", "run", "--approve", debate_id, "--size", "2"])
    assert ok.exit_code == 0, ok.output

    result = runner.invoke(app, ["fund", "ledger", "--tail", "50"])
    assert result.exit_code == 0, result.output
    rows = _rows(result.output)
    (proposal,) = rows["proposal"]
    assert proposal.startswith(f"buy {TICKER} (long) · held ") and " · report " in proposal
    assert proposal.endswith(" filings") or proposal.endswith(" filing")
    checks = rows["limit_check"]
    assert checks[0].startswith("proposal:") and checks[-1].startswith("decision:")
    assert all(" · largest " in c and c.endswith("mandate v1") for c in checks)
    (decision,) = rows["decision"]
    assert decision.startswith(f"approve {TICKER} at 2.0% · by you · ") and " · model $" in decision
    assert "verified" in result.output


@pytest.mark.parametrize(
    ("kind", "payload", "expected"),
    [
        (
            "proposal",
            {"ticker": "X", "action": "sell", "direction": "long", "opening_size": 0.031,
             "report_id": None, "accessions": ["a"]},
            "sell X (long) · held 3.1% · report — · 1 filing",
        ),
        (
            "limit_check",
            {"stage": "decision", "passed": False, "max_size": 0.0, "mandate_version": 2,
             "failed": ["one", "two"]},
            "decision: 2 limits failed · largest 0.0% · mandate v2",
        ),
        (
            "decision",
            {"ticker": "X", "outcome": "reject", "size": None, "mode": "human",
             "actor": "limit_checker", "turns": [{"order": 1}], "cost_usd": None},
            "reject X · by the limit checker · 1 turn · model —",
        ),
        (
            # A debate the room ended on an error: never credited to you, even in human mode.
            "decision",
            {"ticker": "X", "outcome": "reject", "size": None, "mode": "human",
             "actor": "room_error", "turns": [{"order": 1}], "cost_usd": 0.04},
            "reject X · by the room (stopped on an error) · 1 turn · model $0.0400",
        ),
        (
            "decision",
            {"ticker": "X", "outcome": "approve", "size": 0.04, "mode": "autonomous",
             "actor": "pm", "turns": [{"order": n} for n in (1, 2, 3)], "cost_usd": 0.08},
            "approve X at 4.0% · by the PM (autonomous) · 3 turns · model $0.0800",
        ),
    ],
)  # fmt: skip
def test_detail_for_each_case(kind: str, payload: dict[str, object], expected: str) -> None:
    assert fund_cli._detail(kind, payload) == expected  # pyright: ignore[reportPrivateUsage]
