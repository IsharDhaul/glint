"""Market cap for a multi-class company from config/share_classes.yaml (Berkshire).

Share counts are the committed entry (Q2 2026 10-Q cover); prices here are made up for the test.
"""

from datetime import date

from glint.metrics.share_classes import load_share_classes
from tests.metrics.frames import cell, run

BRK = "0001067983"
ROWS = [(BRK, "equity", "mrq", date(2026, 6, 30), 1)]
COMPANY = {"cik": BRK, "tickers": ["BRK.B", "BRK.A"], "primary_ticker": "BRK.B"}


def test_entry_loads() -> None:
    e = load_share_classes()[BRK]
    assert [(c.ticker, c.shares_outstanding) for c in e.classes] == [
        ("BRK.A", 488_450),
        ("BRK.B", 1_408_035_161),
    ]


def test_sum_of_classes() -> None:
    prices = [{"ticker": "BRK.A", "close": 700_000.0}, {"ticker": "BRK.B", "close": 466.0}]
    out = run(ROWS, [COMPANY], prices, share_classes=load_share_classes())
    v, c, m = cell(out, BRK, "market_cap")
    assert v == 488_450 * 700_000.0 + 1_408_035_161 * 466.0
    assert c == "DERIVED_INPUT"
    assert m is not None and "0001193125-26-341032" in m and "BRK.A 488,450 × 700,000.00" in m


def test_class_without_price() -> None:
    prices = [{"ticker": "BRK.B", "close": 466.0}]
    out = run(ROWS, [COMPANY], prices, share_classes=load_share_classes())
    assert cell(out, BRK, "market_cap") == (None, "MISSING_INPUT", "close: no price bars for BRK.A")
