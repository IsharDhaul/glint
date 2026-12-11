"""The two worlds Nebula's recorded suite, its tests, its mock export and its evals run on.

A world is a build, a user database and where the raw files are: everything a tool reads. Both
are rebuilt from committed inputs into a throwaway folder, byte for byte the same each time, so a
recorded reply replays (a recording is keyed by its request, and a tool's result is part of it).

- **The synthetic world** (`synthetic_world`): the research suite's synthetic build (seed 7,
  "Synthetic Co" names, SYN tickers, made-up accessions), with the fund mock's illustrative paper
  fund replayed on its bars and a plain research report on the suite's company. Nothing in it is
  real, and every tool result says so (principle 13).
- **The frozen Adobe world** (`frozen_world`): Adobe and the companies Glint's comps rule sets
  beside it, as the real build `20261211T091610Z` held them, frozen by `freeze` into
  `tests/fixtures/llm/nebula_chat_suite/world/`. Real filings (tier 1) and prices (tier 2),
  trimmed: every row of Adobe's, the peers' current metrics only, and Adobe's annual-report
  extraction as `glint text` cached it. Its user database is empty: no fund, no stored report.
  The build's own warning says it is a trimmed fixture, so its universe counts are never read as
  the market's.
"""

import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any, cast

import duckdb
import orjson
import polars as pl

from glint.api.build import Build, connect_read_only
from glint.contracts.config import load_valuation
from glint.contracts.db import BUILD_TABLES, DB_SCHEMA_VERSION, CurrentPointer, metrics_snapshot_ddl
from glint.contracts.metrics import load_registry
from glint.core.paths import Paths
from glint.filingtext.models import FilingText
from glint.fund import mock as fund_mock
from glint.fund.ledger import deterministic_recorder
from glint.fund.prices import default_benchmark
from glint.llm.gateway import recordings_dir
from glint.nebula.tools.base import FilingReader
from glint.research.service import make_report
from glint.research.suite import BUILD_ID as SYNTHETIC_BUILD_ID
from glint.research.suite import NO_FILING, write_suite_build
from glint.user.db import UserDatabase
from glint.valuation.comps import build_comps

SUITE = "nebula_chat_suite"
WORLD_DIR = recordings_dir(SUITE) / "world"
FROZEN_FILE = WORLD_DIR / "adbe_build.json"
FROZEN_FILING = WORLD_DIR / "adbe_filing_text.json"
FROZEN_TICKER = "ADBE"
SYNTHETIC_STAMP = datetime(2026, 12, 5, 12, 0, tzinfo=UTC)  # when the synthetic report is "made"
FUND_TICKERS = 25  # as `glint fixtures synthetic` passes the fund mock (MOCK_PRICE_TICKERS)
SYNTHETIC_DB, FROZEN_DB, USER_DB = "synthetic.duckdb", "frozen.duckdb", "user.sqlite"
TRIMMED_WARNING = (
    "Trimmed fixture: this build holds Adobe and its comparable companies only, frozen from a "
    "real build. Its company counts are the fixture's, not the market's."
)

# Tables frozen for the company alone, and tables frozen for it and its peers.
_COMPANY_TABLES = ("financials", "metric_history", "flags")
_PEER_TABLES = ("companies", "metrics_snapshot", "metric_notes")


@dataclass
class World:
    build: Build
    user_db: UserDatabase
    paths: Paths
    filing_reader: FilingReader | None = None  # None: the tools' own (documents on disk)

    def close(self) -> None:
        self.build.con.close()


def open_build(path: Path, *, synthetic: bool) -> Build:
    """A `Build` over one file, as the API's manager opens it (read-only)."""
    con = connect_read_only(path)
    meta = {str(k): str(v) for k, v in con.execute("SELECT key, value FROM build_meta").fetchall()}
    pointer = CurrentPointer(
        build_id=meta["build_id"],
        path=path.name,
        db_schema_version=DB_SCHEMA_VERSION,
        synthetic=synthetic,
        created_at=datetime.fromisoformat(meta["created_at"]),
    )
    return Build(pointer=pointer, path=path, con=con, meta=meta)


# --- the synthetic world -------------------------------------------------------------------------


def synthetic_world(folder: Path) -> World:
    """The research suite's synthetic build with an illustrative fund and one plain report,
    written into `folder` and opened."""
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / SYNTHETIC_DB
    cik = write_suite_build(path)
    with duckdb.connect(str(path), read_only=True) as con:
        tickers = [
            str(r[0])
            for r in con.execute(
                "SELECT primary_ticker FROM companies ORDER BY cik LIMIT ?", [FUND_TICKERS]
            ).fetchall()
        ]
    fund_mock.build_history(path, tickers, folder / USER_DB).close()
    world = open_synthetic(folder)
    ids = deterministic_recorder(SYNTHETIC_STAMP)
    make_report(
        world.build.cursor(),
        cik,
        registry=load_registry(treat_all_as_live=True),
        build_id=SYNTHETIC_BUILD_ID,
        valuation=load_valuation(),
        filing=None,
        filing_null_reason=NO_FILING,
        user_db=world.user_db,
        gateway=None,
        tickers=None,
        no_llm=True,
        clock=lambda: SYNTHETIC_STAMP,
        make_id=ids.new_id,
    )
    return world


def open_synthetic(folder: Path) -> World:
    """A synthetic world already written into `folder` (a test's copy of one)."""
    return World(
        open_build(folder / SYNTHETIC_DB, synthetic=True),
        UserDatabase(folder / USER_DB),
        Paths(raw_dir=folder / "raw", db_dir=folder),
    )


# --- the frozen Adobe world ----------------------------------------------------------------------


def _typed(value: Any, sql_type: str) -> Any:
    """A JSON value as the column's Python type (dates and timestamps are frozen as ISO text)."""
    if value is None or not isinstance(value, str):
        return value
    if sql_type == "DATE":
        return date.fromisoformat(value)
    if sql_type.startswith("TIMESTAMP"):
        return datetime.fromisoformat(value)
    return value


def _load_table(con: duckdb.DuckDBPyConnection, table: str, frozen: dict[str, Any]) -> None:
    types = {str(r[0]): str(r[1]) for r in con.execute(f"DESCRIBE {table}").fetchall()}
    columns = [c for c in cast(list[str], frozen["columns"]) if c in types]
    keep = [i for i, c in enumerate(cast(list[str], frozen["columns"])) if c in types]
    rows = [
        [_typed(row[i], types[c]) for i, c in zip(keep, columns, strict=True)]
        for row in cast(list[list[Any]], frozen["rows"])
    ]
    if rows:
        quoted = ", ".join(f'"{c}"' for c in columns)
        marks = ", ".join("?" for _ in columns)
        con.executemany(f"INSERT INTO {table} ({quoted}) VALUES ({marks})", rows)


def frozen_world(folder: Path, file: Path = FROZEN_FILE, filing: Path = FROZEN_FILING) -> World:
    """Adobe and its comparable companies as the real build held them (see the module's note)."""
    folder.mkdir(parents=True, exist_ok=True)
    frozen = orjson.loads(file.read_bytes())
    path = folder / FROZEN_DB
    path.unlink(missing_ok=True)
    with duckdb.connect(str(path)) as con:
        for ddl in BUILD_TABLES.values():
            con.execute(ddl)
        con.execute(metrics_snapshot_ddl(load_registry()))
        for table, body in cast(dict[str, dict[str, Any]], frozen["tables"]).items():
            _load_table(con, table, body)
        con.execute(
            "INSERT INTO pipeline_runs VALUES (?, ?, ?, 'warn', '{}', '{}', '{}', ?)",
            [
                "frozen",
                datetime.fromisoformat(frozen["frozen_at"]),
                datetime.fromisoformat(frozen["frozen_at"]),
                orjson.dumps([TRIMMED_WARNING]).decode(),
            ],
        )
    # What recomputing a metric reads beside the build: WT-01's per-company columns.
    raw = folder / "raw"
    sec = raw / "sec" / str(frozen["raw_companies"]["folder"])
    sec.mkdir(parents=True, exist_ok=True)
    pl.DataFrame(frozen["raw_companies"]["rows"]).write_parquet(sec / "companies.parquet")
    (folder / "filing_text.json").write_bytes(filing.read_bytes())
    UserDatabase(folder / USER_DB).ensure()
    return open_frozen(folder)


def open_frozen(folder: Path) -> World:
    """A frozen world already written into `folder` (a test's copy of one)."""
    text = FilingText.model_validate_json((folder / "filing_text.json").read_bytes())

    def reader(ticker: str, _paths: Paths) -> tuple[FilingText | None, bool, str | None]:
        if ticker.upper() == FROZEN_TICKER:
            return text, True, None
        return None, False, f"{ticker}'s annual report hasn't been fetched in this fixture."

    return World(
        open_build(folder / FROZEN_DB, synthetic=False),
        UserDatabase(folder / USER_DB),
        Paths(raw_dir=folder / "raw", db_dir=folder),
        reader,
    )


def _rows(con: duckdb.DuckDBPyConnection, sql: str, params: list[Any]) -> dict[str, list[Any]]:
    cur = con.execute(sql, params)
    return {"columns": [d[0] for d in cur.description], "rows": [list(r) for r in cur.fetchall()]}


def freeze(
    build_db: Path,
    raw_dir: Path,
    *,
    ticker: str = FROZEN_TICKER,
    out: Path = FROZEN_FILE,
    filing_out: Path = FROZEN_FILING,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> dict[str, int]:
    """Freeze one company and its comps peers from a real build, read-only, into the fixture.

    Run by hand, once (docs/decisions/WT-71.md): the recordings depend on every byte of it.
    Returns the row count of each frozen table."""
    registry = load_registry()
    con = connect_read_only(build_db)
    try:
        found = con.execute(
            "SELECT cik FROM companies WHERE primary_ticker = ?", [ticker]
        ).fetchone()
        if found is None:
            raise ValueError(f"no company {ticker!r} in {build_db}")
        cik = str(found[0])
        comps = build_comps(con.cursor(), cik, load_valuation().peers, registry, None)
        ciks = [cik, *sorted(p.cik for p in comps.peers)]
        tickers = [ticker, *sorted(p.ticker for p in comps.peers)]
        benchmark = default_benchmark()
        tables: dict[str, dict[str, list[Any]]] = {
            "build_meta": _rows(con, "SELECT * FROM build_meta ORDER BY key", []),
        }
        for table in _PEER_TABLES:
            tables[table] = _rows(
                con, f"SELECT * FROM {table} WHERE list_contains(?, cik) ORDER BY ALL", [ciks]
            )
        for table in _COMPANY_TABLES:
            tables[table] = _rows(con, f"SELECT * FROM {table} WHERE cik = ? ORDER BY ALL", [cik])
        tables["price_stats"] = _rows(
            con, "SELECT * FROM price_stats WHERE list_contains(?, ticker) ORDER BY ALL", [tickers]
        )
        for table in ("prices_daily", "price_splits"):
            tables[table] = _rows(
                con,
                f"SELECT * FROM {table} WHERE list_contains(?, ticker) ORDER BY ALL",
                [[ticker, benchmark]],
            )
    finally:
        con.close()
    sec = raw_dir / "sec"
    folder = max(p for p in sec.iterdir() if (p / "companies.parquet").exists())
    raw = pl.read_parquet(folder / "companies.parquet").filter(pl.col("cik").is_in(ciks))
    keep = [c for c in ("cik", "last_annual_form", "listed_classes") if c in raw.columns]
    body = {
        "note": "Adobe and its comps peers, frozen from a real build, read-only. Real filings "
        "(tier 1) and prices (tier 2), trimmed. See glint/nebula/world.py.",
        "frozen_at": now().isoformat(timespec="seconds"),
        "ticker": ticker,
        "tables": tables,
        "raw_companies": {"folder": folder.name, "rows": raw.select(keep).sort("cik").to_dicts()},
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(orjson.dumps(body) + b"\n")
    text_dir = raw_dir / "sec-text" / cik
    extracts = sorted(text_dir.glob("*/extract-*.json"))
    annual = [
        FilingText.model_validate_json(p.read_bytes())
        for p in extracts
        if '"form": "10-K"' in p.read_text()
    ]
    latest = max(annual, key=lambda f: f.filed)
    filing_out.write_bytes(latest.model_dump_json(indent=2).encode() + b"\n")
    return {name: len(t["rows"]) for name, t in tables.items()}


def in_temp[T](make: Callable[[Path], World], use: Callable[[World], T]) -> T:
    """Build a world in a temporary folder, use it, and remove it."""
    with tempfile.TemporaryDirectory(prefix="glint-nebula-") as tmp:
        world = make(Path(tmp))
        try:
            return use(world)
        finally:
            world.close()
