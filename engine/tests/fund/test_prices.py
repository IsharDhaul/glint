"""The fund's view of a build's bars, splits and calendar."""

from datetime import date
from pathlib import Path

import duckdb

from glint.contracts.db import COMPANIES, PRICE_SPLITS, PRICES_DAILY
from glint.contracts.enums import Sector
from glint.fund.prices import PriceBook

D = [date(2026, 1, d) for d in (2, 5, 6, 7, 8)]


def _build(tmp_path: Path) -> duckdb.DuckDBPyConnection:
    con = duckdb.connect(str(tmp_path / "b.duckdb"))
    for ddl in (COMPANIES, PRICES_DAILY, PRICE_SPLITS):
        con.execute(ddl)
    for d, c in zip(D, (500.0, 501.0, 502.0, 503.0, 504.0), strict=True):
        con.execute(
            "INSERT INTO prices_daily (ticker, date, close, volume) VALUES ('SPY',?,?,1e6)", [d, c]
        )
    for d, c in zip(D[:4], (100.0, 102.0, 51.0, 52.0), strict=True):
        con.execute(
            "INSERT INTO prices_daily (ticker, date, close, volume) VALUES ('AAA',?,?,10)", [d, c]
        )
    # a bar on a non-session (Saturday) is ignored
    con.execute(
        "INSERT INTO prices_daily (ticker, date, close) VALUES ('AAA', DATE '2026-01-03', 1.0)"
    )
    con.execute("INSERT INTO price_splits VALUES ('AAA', DATE '2026-01-06', 1, 2)")
    con.execute(
        "INSERT INTO companies (cik, name, tickers, primary_ticker, sector, kind,"
        " is_foreign_filer, is_reit, has_facts, nt_filing_12m, fy_end_changed)"
        " VALUES ('0000000001', 'A', ['AAA', 'AAB'], 'AAA', 'Technology', 'operating',"
        " false, false, true, false, false)"
    )
    return con


def test_from_build(tmp_path: Path) -> None:
    pb = PriceBook.from_build(_build(tmp_path), "b1", benchmark="SPY")
    assert pb.calendar == tuple(D)
    assert pb.close("AAA", D[1]) == 102.0
    assert pb.close("AAA", date(2026, 1, 3)) is None
    assert pb.close("AAA", D[4]) is None
    m = pb.mark("AAA", D[4])
    assert m is not None and (m.close, m.close_date, m.frozen) == (52.0, D[3], True)
    m = pb.mark("AAA", D[3])
    assert m is not None and not m.frozen
    assert pb.mark("AAA", date(2025, 12, 31)) is None
    assert [s.ratio for s in pb.splits_between("AAA", D[1], D[2])] == [2.0]
    assert pb.splits_between("AAA", D[2], D[4]) == []
    assert pb.split_ratio("AAA", D[0], D[4]) == 2.0
    assert pb.split_ratio("AAA", D[2], D[4]) == 1.0  # split at D[2]'s open is already in
    ref = pb.company("AAB")
    assert (ref.cik, ref.sector) == ("0000000001", Sector.TECHNOLOGY)
    assert pb.company("ZZZ").cik is None
    assert not pb.has_bars("ZZZ")


def test_sessions_and_next_session(tmp_path: Path) -> None:
    pb = PriceBook.from_build(_build(tmp_path), "b1", benchmark="SPY")
    assert pb.sessions(D[0], D[2]) == D[1:3]
    assert pb.sessions(None, D[1]) == D[:2]
    assert pb.next_session(D[1]) == D[2]
    assert pb.next_session(date(2026, 1, 3)) == D[1]
    assert pb.next_session(D[4]) == date(2026, 1, 9)  # beyond the build: next weekday
    assert pb.first_session_on_or_after(date(2026, 1, 3)) == D[1]
    assert pb.first_session_on_or_after(date(2026, 2, 1)) is None
