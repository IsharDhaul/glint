"""INPUT_EXCLUDES on total_debt-based values when the filing doesn't place the finance lease
(`companies.finance_lease_status = 'not_stated'`; user decision 2026-11-22)."""

from datetime import date

import polars as pl

from tests.metrics.frames import cell, run

MRQ = date(2026, 6, 30)
EVIDENCE = (
    "FinanceLeaseLiabilityNoncurrent 500,000,000 at 2026-06-30; no filing names its "
    "balance-sheet line (10-Q 0000000001-26-000020, 10-K 0000000001-26-000005)"
)


def _out(lease_cols: bool = True) -> pl.DataFrame:
    rows = [(c, item, "mrq", MRQ, v) for c in "USN" for item, v in
            (("total_debt", 100), ("equity", 50), ("cash", 10))]  # fmt: skip
    cos = [{"cik": c} for c in "USN"]
    if lease_cols:
        cos = [
            {"cik": "U", "finance_lease_status": "not_stated", "finance_lease_evidence": EVIDENCE},
            {"cik": "S", "finance_lease_status": "stated", "finance_lease_evidence": "10-K …"},
            {"cik": "N", "finance_lease_status": None, "finance_lease_evidence": None},
        ]
    return run(rows, cos)


def test_unstated_lease_is_noted_on_debt_values() -> None:
    out = _out()
    for metric_id in ("debt_to_equity", "net_debt"):
        value, code, msg = cell(out, "U", metric_id)
        assert value is not None and code == "INPUT_EXCLUDES"
        assert msg == ("total_debt leaves out a finance lease (the filing doesn't say where it's "
                       f"presented): {EVIDENCE}")  # fmt: skip
    assert cell(out, "U", "debt_to_equity")[0] == 2.0  # the value itself is unchanged


def test_stated_or_no_lease_gets_no_note() -> None:
    out = _out()
    for cik in "SN":
        assert cell(out, cik, "debt_to_equity") == (2.0, None, None)


def test_frames_without_the_columns_still_compute() -> None:
    assert cell(_out(lease_cols=False), "U", "debt_to_equity") == (2.0, None, None)
