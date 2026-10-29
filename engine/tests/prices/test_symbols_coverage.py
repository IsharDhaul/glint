from datetime import date
from pathlib import Path

import orjson
import pytest

from glint.core.paths import Paths
from glint.core.settings import Settings
from glint.ingest.prices.coverage import (
    UniverseTicker,
    coverage_report,
    load_universe,
    universe_from_tickers_doc,
)
from glint.ingest.prices.store import bars_frame
from glint.ingest.prices.symbols import (
    canonical_from_massive,
    canonical_from_sec,
    canonical_from_yahoo,
    to_massive,
    to_yahoo,
)
from tests.prices.helpers import bar

FIXTURE = Path(__file__).parents[1] / "fixtures" / "sec" / "company_tickers_exchange.json"
DAY = date(2026, 10, 27)


@pytest.mark.parametrize(
    ("canonical", "massive", "yahoo", "sec"),
    [
        ("AAPL", "AAPL", "AAPL", "AAPL"),
        ("BRK.B", "BRK.B", "BRK-B", "BRK-B"),
        ("BRK.A", "BRK.A", "BRK-A", "BRK-A"),
        ("GOOG", "GOOG", "GOOG", "GOOG"),
        ("F", "F", "F", "F"),
    ],
)
def test_symbol_round_trips(canonical: str, massive: str, yahoo: str, sec: str) -> None:
    assert canonical_from_massive(massive) == canonical
    assert to_massive(canonical) == massive
    assert canonical_from_yahoo(yahoo) == canonical
    assert to_yahoo(canonical) == yahoo
    assert canonical_from_sec(sec) == canonical


def test_massive_preferred_is_left_alone() -> None:
    # lower-case marks a preferred; it must never collapse into a common ticker
    assert canonical_from_massive("BACpB") == "BACpB"


def test_universe_from_real_sec_fixture() -> None:
    universe = universe_from_tickers_doc(orjson.loads(FIXTURE.read_bytes()))
    tickers = {u.ticker for u in universe}
    assert {"AAPL", "BRK.B", "GOOG", "GOOGL"} <= tickers
    assert all(u.exchange in {"NYSE", "Nasdaq", "NYSE American"} for u in universe)


def test_load_universe_picks_newest_dated_folder(settings: Settings) -> None:
    paths = Paths.from_settings(settings)
    doc = {"fields": ["cik", "name", "ticker", "exchange"], "data": [[1, "A Co", "AAA", "NYSE"]]}
    newer = {"fields": doc["fields"], "data": [[2, "B Co", "BBB-A", "Nasdaq"]]}
    for folder, body in (("2026-10-27", doc), ("2026-10-28", newer)):
        (paths.sec_raw / folder).mkdir(parents=True)
        (paths.sec_raw / folder / "company_tickers_exchange.json").write_bytes(orjson.dumps(body))
    loaded = load_universe(paths)
    assert loaded is not None
    assert [u.ticker for u in loaded[0]] == ["BBB.A"]
    assert loaded[1].parent.name == "2026-10-28"


def test_load_universe_absent(settings: Settings) -> None:
    assert load_universe(Paths.from_settings(settings)) is None


def test_coverage_report() -> None:
    universe = [
        UniverseTicker("AAPL", "Nasdaq"),
        UniverseTicker("BRK.B", "NYSE"),
        UniverseTicker("GONE", "NYSE"),
        UniverseTicker("TINY", "NYSE American"),
    ]
    bars = bars_frame(
        [
            bar("AAPL", DAY, 260.0, 1e6),
            bar("BRK.B", DAY, 450.0, 1e5),
            bar("TINY", DAY, 1.0, 10),
            bar("SPY", DAY, 600.0, 1e7),  # ETF: priced, not in the universe
            bar("QQQ", DAY, 500.0, 1e7),
        ]
    )
    r = coverage_report(universe, bars, DAY, source="sec/2026-10-27")
    assert (r["universe_tickers"], r["priced"]) == (4, 3)
    assert r["coverage"] == 0.75
    assert r["universe_without_price"] == ["GONE"]
    assert [x["ticker"] for x in r["prices_not_in_universe_top50"]] == ["SPY", "QQQ"]
    assert r["prices_not_in_universe_count"] == 2
    assert r["by_exchange"]["NYSE"] == {"universe": 2, "priced": 1}
