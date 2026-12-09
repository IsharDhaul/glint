"""Filing-evidence fixtures: a bulk folder and a raw text cache built from real trimmed data.

- `fixtures/CIK0000320193.json`, `fixtures/CIK0000796343.json`: AAPL's and ADBE's real
  submissions documents from the SEC bulk download of 2026-12-09, `recent` rows filed since
  2025-06-01 kept (every form, so the filter meets real Form 4s, 144s and S-8s), `files` kept.
- `fixtures/company_tickers_exchange.json`: SEC's ticker file, four rows.
- The filings themselves are `glint fixtures sec-text` fixtures (engine/tests/fixtures/sec-text),
  unpacked into a temporary raw folder as `fetch.py` would have left them.
- The session calendar is NYSE's for 2025-06-02 to 2026-12-08 (weekdays less the exchange's
  holidays), as SPY's bars in a build would give it, held in the broker's own `PriceBook`.
"""

import shutil
import zipfile
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import orjson
import pytest

from glint.contracts.enums import LlmMode
from glint.core.paths import Paths
from glint.core.settings import Settings
from glint.evidence.availability import Calendar
from glint.fixtures.sec_text import FIXTURE_DIR, materialize
from glint.fund.prices import PriceBook, Series
from glint.llm.client import Gateway
from glint.llm.config import GatewayConfig
from glint.llm.gateway import recordings_dir
from glint.llm.transport import ReplayTransport
from glint.user.db import UserDatabase
from tests.conftest import make_settings

HERE = Path(__file__).parent / "fixtures"
BULK_DAY = "2026-12-09"
SUITE = "evidence_suite_run"  # where `glint llm record glint.evidence.suite:run` writes
NOW = datetime(2026, 12, 9, 12, 0, tzinfo=UTC)

# Every sec-text fixture the evidence tests read.
TEXT_FIXTURES = (
    "AAPL-10-K",
    "AAPL-10-Q",
    "AAPL-10-K-2025",
    "AAPL-8-K-2026-07",
    "AAPL-8-K-2026-11",
    "AAPL-8-K-8.01",
    "ADBE-8-K-2026-06",
    "ADBE-8-K-7.01",
    "ADBE-8-K-2026-09",
    "LOW-8-K",
    "NVDA-8-K",
)

# NYSE full-day closures, 2025-06 to 2026-12 (nyse.com holiday calendar).
NYSE_HOLIDAYS = frozenset(
    date.fromisoformat(d)
    for d in (
        "2025-06-19",
        "2025-07-04",
        "2025-09-01",
        "2025-11-27",
        "2025-12-25",
        "2026-01-01",
        "2026-01-19",
        "2026-02-16",
        "2026-04-03",
        "2026-05-25",
        "2026-06-19",
        "2026-07-03",
        "2026-09-07",
        "2026-11-26",
    )
)
CALENDAR_END = date(2026, 12, 8)  # the last session in the build the demo used


def sessions(start: date = date(2025, 6, 2), end: date = CALENDAR_END) -> tuple[date, ...]:
    out: list[date] = []
    d = start
    while d <= end:
        if d.weekday() < 5 and d not in NYSE_HOLIDAYS:
            out.append(d)
        d += timedelta(days=1)
    return tuple(out)


def price_book(end: date = CALENDAR_END) -> PriceBook:
    days = sessions(end=end)
    spy = Series(dates=days, closes=tuple(100.0 for _ in days), volumes=tuple(None for _ in days))
    return PriceBook.from_series("test-build", {"SPY": spy})


@pytest.fixture
def calendar() -> Calendar:
    return Calendar(sessions=price_book(), source="test calendar: NYSE sessions to 2026-12-08")


def submission(cik: str) -> dict[str, Any]:
    doc: dict[str, Any] = orjson.loads((HERE / f"CIK{cik}.json").read_bytes())
    return doc


def write_bulk(raw: Path) -> Path:
    folder = raw / "sec" / BULK_DAY
    folder.mkdir(parents=True, exist_ok=True)
    shutil.copy(HERE / "company_tickers_exchange.json", folder)
    with zipfile.ZipFile(folder / "submissions.zip", "w") as zf:
        for p in sorted(HERE.glob("CIK*.json")):
            zf.writestr(p.name, p.read_bytes())
    (folder / "manifest.json").write_text("{}")
    return folder


def unpack_text_fixtures(raw: Path, names: tuple[str, ...] = TEXT_FIXTURES) -> dict[str, Path]:
    return {name: materialize(FIXTURE_DIR / name, raw) for name in names}


@pytest.fixture
def evidence_paths(settings: Settings) -> Paths:
    """A raw folder holding the bulk download and every filing the AAPL/ADBE windows need."""
    write_bulk(settings.raw_dir)
    unpack_text_fixtures(settings.raw_dir)
    return Paths.from_settings(settings)


def replay_gateway(tmp_path: Path) -> Gateway:
    s = make_settings(
        db_dir=tmp_path / "data",
        raw_dir=tmp_path / "raw",
        llm_cache_dir=tmp_path / "llm-cache",
        llm_mode=LlmMode.REPLAY.value,
    )
    db = UserDatabase(tmp_path / "data" / "user.sqlite")
    db.ensure()
    cfg = replace(GatewayConfig.resolve(s), api_key=None)
    return Gateway(cfg, ReplayTransport(recordings_dir(SUITE)), db, clock=lambda: NOW)
