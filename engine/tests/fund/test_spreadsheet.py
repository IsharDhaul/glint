"""A replay over fixture prices matches a hand-checked spreadsheet (WT-26 acceptance, box 2).

`fixtures/replay-check.xlsx` computes the scenario in `fixtures/scenario.yaml` with spreadsheet
formulas only: inputs typed in from the fixture files, then cash, shares, marks, NAV and drawdown
per session, built independently of the engine. Sessions 2026-01-05 (first fills), 2026-01-12
(split, frozen name, a buy rejected for cash, a whole-share rounding) and 2026-01-13 (selling the
split position) were checked line by line by hand. `replay-check.csv` is the workbook's computed
Sessions sheet; this test replays the scenario and compares every session to it.
"""

import csv
from datetime import date
from pathlib import Path

import pytest

from glint.fund.book import book_at
from glint.fund.replay import load_scenario, run_scenario
from tests.fund.helpers import FIXTURES, SCENARIO_YAML, fixture_prices

SHEET_CSV = FIXTURES / "replay-check.csv"
HAND_CHECKED = {date(2026, 1, 5), date(2026, 1, 12), date(2026, 1, 13)}


def test_replay_matches_the_spreadsheet(tmp_path: Path) -> None:
    with SHEET_CSV.open() as fh:
        sheet = {date.fromisoformat(r["session"]): r for r in csv.DictReader(fh)}
    assert set(sheet) >= HAND_CHECKED
    prices = fixture_prices()
    con, run = run_scenario(prices, load_scenario(SCENARIO_YAML), tmp_path / "u.sqlite")
    assert [s.session for s in run.sessions] == sorted(sheet)
    for s in run.sessions:
        row = sheet[s.session]
        b = book_at(con, run.owner_id, run.fund_id, 100_000, s.session)
        got = {
            "cash": s.cash,
            "positions_value": s.positions_value,
            "nav": s.nav,
            "spy_close": s.spy_close,
            "drawdown": s.drawdown,
            "AAA": b.quantity("AAA"),
            "BBB": b.quantity("BBB"),
            "CCC": b.quantity("CCC"),
        }
        for key, value in got.items():
            assert value == pytest.approx(float(row[key]), abs=1e-6), (s.session, key)
