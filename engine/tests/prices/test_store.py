from datetime import date

import polars as pl
import pytest

from glint.core.filelock import LockTimeoutError, raw_lock
from glint.core.paths import Paths
from glint.core.settings import Settings
from glint.ingest.prices.models import Split
from glint.ingest.prices.store import NotLockedError, PriceStore
from tests.prices.helpers import bar

D1, D2, D3 = date(2026, 10, 26), date(2026, 10, 27), date(2026, 10, 28)


@pytest.fixture
def store(settings: Settings) -> PriceStore:
    return PriceStore(Paths.from_settings(settings))


def test_write_and_read_partitions(store: PriceStore) -> None:
    with store.writer():
        store.write_day(D1, [bar("MSFT", D1, 400.0), bar("AAPL", D1, 260.0)], source="massive")
        store.write_day(D2, [bar("AAPL", D2, 262.0)], source="massive")
    assert store.partition_path(D1).name == "part.parquet"
    assert store.partition_path(D1).parent.name == "date=2026-10-26"
    assert store.dates_on_disk() == [D1, D2]
    df = store.read_bars()
    assert df.columns == ["ticker", "date", "open", "high", "low", "close", "volume", "vwap"]
    assert df.select("ticker", "date", "close").rows() == [
        ("AAPL", D1, 260.0),
        ("AAPL", D2, 262.0),
        ("MSFT", D1, 400.0),
    ]
    assert store.read_bars(tickers=["MSFT"]).height == 1
    assert store.read_bars(start=D2).height == 1


def test_writes_need_the_lock(store: PriceStore) -> None:
    with pytest.raises(NotLockedError):
        store.write_day(D1, [bar("AAPL", D1, 1.0)], source="massive")
    with pytest.raises(NotLockedError):
        store.add_holiday(D1, source="test")


def test_writer_takes_raw_lock(store: PriceStore) -> None:
    with raw_lock(store.paths.raw_dir), pytest.raises(LockTimeoutError):  # noqa: SIM117
        with store.writer():
            pass


def test_rejects_empty_and_mismatched_days(store: PriceStore) -> None:
    with store.writer():
        with pytest.raises(ValueError, match="holiday"):
            store.write_day(D1, [], source="massive")
        with pytest.raises(ValueError, match="passed as"):
            store.write_day(D1, [bar("AAPL", D2, 1.0)], source="massive")


def test_no_temp_files_left(store: PriceStore) -> None:
    with store.writer():
        store.write_day(D1, [bar("AAPL", D1, 1.0)], source="massive")
    leftovers = [p for p in store.root.rglob("*") if p.name.endswith(".tmp")]
    assert leftovers == []


def test_stray_temp_partition_is_not_a_date(store: PriceStore) -> None:
    # a process killed mid-write leaves only a .tmp file: that date must still count as missing
    tmp = store.partition_path(D3).with_name("part.parquet.tmp")
    tmp.parent.mkdir(parents=True)
    tmp.write_bytes(b"half a file")
    assert store.dates_on_disk() == []


def test_holidays_are_recorded_once(store: PriceStore) -> None:
    with store.writer():
        store.add_holiday(date(2026, 1, 1), source="massive")
        store.add_holiday(date(2026, 1, 1), source="massive")
        store.add_holiday(date(2025, 12, 25), source="massive")
    assert store.holidays() == {date(2026, 1, 1), date(2025, 12, 25)}


def test_merge_splits_dedupes(store: PriceStore) -> None:
    s = Split("NVDA", date(2024, 6, 10), 1, 10, "forward_split")
    with store.writer():
        assert store.merge_splits([s]) == 1
        assert store.merge_splits([s, Split("X", date(2024, 1, 2), 10, 1)]) == 1
    df = store.load_splits()
    assert df.select("ticker", "execution_date").rows() == [
        ("X", date(2024, 1, 2)),
        ("NVDA", date(2024, 6, 10)),
    ]


def test_empty_store_reads_cleanly(store: PriceStore) -> None:
    assert store.dates_on_disk() == []
    assert store.latest_date() is None
    assert store.read_bars().height == 0
    assert store.load_splits().schema["execution_date"] == pl.Date
