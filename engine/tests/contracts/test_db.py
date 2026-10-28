import duckdb

from glint.contracts.db import BUILD_TABLES, USER_TABLES, metrics_snapshot_ddl
from tests.contracts.test_screen import REGISTRY


def test_all_ddl_executes() -> None:
    con = duckdb.connect()
    for ddl in [*BUILD_TABLES.values(), *USER_TABLES.values(), metrics_snapshot_ddl(REGISTRY)]:
        con.execute(ddl)
    cols = {r[0]: r[1] for r in con.execute("DESCRIBE metrics_snapshot").fetchall()}
    assert cols["roic"] == "DOUBLE"
    assert cols["dps_no_cut_5y"] == "BOOLEAN"
    assert cols["cik"] == "VARCHAR"
