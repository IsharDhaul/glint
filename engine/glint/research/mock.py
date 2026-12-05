"""Research answers for mock mode (WT-29): `web/mocks/research.json`.

`glint fixtures synthetic` calls `export_mocks` after writing the synthetic build. The file maps a
ticker to the body of `GET /api/research/{ticker}`, made by the same code the API runs. These are
plain reports (`no_llm`): mock mode never calls a model, and a plain report is what the page must
render without one. Ids and timestamps are fixed so the file regenerates byte for byte, and the
reports are written to a throwaway user database, never `data/user.sqlite`.
"""

import tempfile
from datetime import UTC, datetime
from pathlib import Path

import duckdb
import orjson

from glint.api.search import SearchIndex
from glint.contracts.research import ResearchResponse
from glint.core.paths import Paths
from glint.research.service import report_on_build
from glint.user.db import UserDatabase

MOCK_FILE = "research.json"
CREATED = datetime(2026, 1, 2, 8, 0, tzinfo=UTC)  # the synthetic build's fundamentals date


def export_mocks(build_db: Path, tickers: list[str], out: Path) -> None:
    bodies: dict[str, object] = {}
    with tempfile.TemporaryDirectory() as tmp, duckdb.connect(str(build_db), read_only=True) as con:
        row = con.execute("SELECT value FROM build_meta WHERE key = 'build_id'").fetchone()
        build_id = str(row[0]) if row else "synthetic"
        index = SearchIndex.from_connection(con)
        user_db = UserDatabase(Path(tmp) / "user.sqlite")
        for ticker in tickers:
            if index.lookup(ticker) is None:
                continue
            counter = iter(range(1_000_000))
            made = report_on_build(
                con, ticker, build_id=build_id, synthetic=True, index=index,
                paths=Paths(raw_dir=Path(tmp) / "raw", db_dir=Path(tmp)), user_db=user_db,
                gateway=None, no_llm=True, clock=lambda: CREATED,
                make_id=lambda t=ticker, c=counter: f"mock-{t.lower()}-{next(c):04d}",
            )  # fmt: skip
            bodies[ticker] = ResearchResponse(build_id=build_id, report=made.report).model_dump(
                mode="json"
            )
    out.mkdir(parents=True, exist_ok=True)
    (out / MOCK_FILE).write_bytes(
        orjson.dumps(bodies, option=orjson.OPT_INDENT_2 | orjson.OPT_SORT_KEYS) + b"\n"
    )
