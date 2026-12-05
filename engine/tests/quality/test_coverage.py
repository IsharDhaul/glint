"""Coverage per metric on the default universe (WT-19 step 4)."""

import duckdb
import pytest

from glint.contracts.db import SNAPSHOT_FIXED_COLUMNS
from glint.quality.coverage import _share, coverage  # pyright: ignore[reportPrivateUsage]

FIXED = ", ".join(f"{name} {sql}" for name, sql in SNAPSHOT_FIXED_COLUMNS)


def _snapshot(rows: list[tuple[str, str | None, str, bool, float | None, bool | None]]):
    """(cik, exchange, kind, has_facts, roic, piotroski_pass) rows in a bare snapshot."""
    con = duckdb.connect()
    con.execute(f"CREATE TABLE metrics_snapshot ({FIXED}, roic DOUBLE, flag BOOLEAN)")
    for cik, exchange, kind, facts, roic, flag in rows:
        con.execute(
            "INSERT INTO metrics_snapshot (cik, ticker, name, sector, kind, exchange,"
            " is_foreign_filer, is_stale, has_facts, roic, flag)"
            " VALUES (?, ?, ?, 'Technology', ?, ?, false, false, ?, ?, ?)",
            [cik, cik, cik, kind, exchange, facts, roic, flag],
        )
    return con


def test_share_of_the_default_universe_with_a_value() -> None:
    con = _snapshot(
        [
            ("1", "NYSE", "operating", True, 0.1, True),
            ("2", "Nasdaq", "operating", True, None, False),
            ("3", "NYSE American", "operating", True, 0.2, None),
            # Outside the default universe: never in the numerator or the denominator.
            ("4", "OTC", "operating", True, 0.3, True),
            ("5", None, "operating", True, 0.3, True),
            ("6", "NYSE", "fund", True, 0.3, True),
            ("7", "NYSE", "operating", False, None, None),
        ]
    )
    assert coverage(con, ["roic", "flag"]) == {"roic": 0.6667, "flag": 0.6667}


def test_false_is_a_value() -> None:
    con = _snapshot([("1", "NYSE", "operating", True, None, False)])
    assert coverage(con, ["flag"]) == {"flag": 1.0}


def test_synthetic_companies_stand_in_for_operating_ones() -> None:
    con = _snapshot([("1", "NYSE", "synthetic", True, 0.1, None)])
    assert coverage(con, ["roic"]) == {"roic": 1.0}


def test_empty_universe_is_null_not_zero() -> None:
    con = _snapshot([("1", "OTC", "operating", True, 0.1, None)])
    assert coverage(con, ["roic"]) == {"roic": None}


def test_an_id_the_snapshot_lacks_is_left_out() -> None:
    con = _snapshot([("1", "NYSE", "operating", True, 0.1, None)])
    assert coverage(con, ["roic", "not_a_column"]) == {"roic": 1.0}
    assert coverage(con, []) == {}


@pytest.mark.parametrize("ids", [["roic"], ["flag", "roic"]])
def test_order_does_not_matter(ids: list[str]) -> None:
    con = _snapshot([("1", "NYSE", "operating", True, 0.1, None)])
    assert coverage(con, ids)["roic"] == 1.0


def test_rounding_never_claims_full_or_empty_coverage() -> None:

    assert _share(29_999, 30_000) == 0.9999  # not 1.0
    assert _share(1, 30_000) == 0.0001  # not 0.0
    assert _share(30_000, 30_000) == 1.0
    assert _share(0, 30_000) == 0.0
    assert _share(2, 3) == 0.6667
