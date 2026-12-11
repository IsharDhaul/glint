"""Each holding's next review for mock mode: `web/mocks/fund_next_reviews.json`.

`glint fixtures synthetic` calls `export_mock` after the fund mock, with the throwaway
`user.sqlite` the illustrative fund was replayed into (`glint.fund.mock`). It is the answer of
`GET /api/fund/reviews/next` for that fund at the build's last session, computed by
`agents.runner.next_reviews`: no model, no network, nothing written. That fund's orders were
placed by a scenario, not decided by a debate, so every holding says it has no decision to be
reviewed by; that is the engine's honest answer, not a stand-in.
"""

import tempfile
from pathlib import Path

import duckdb
import orjson

from glint.agents.debate import Room
from glint.agents.mock import replay_config
from glint.agents.runner import next_reviews
from glint.contracts.room import NextReviewsResponse
from glint.fund.clock import ReplayClock
from glint.fund.prices import PriceBook
from glint.llm.client import Gateway
from glint.user.db import UserDatabase

MOCK_FILE = "fund_next_reviews.json"


def response(build_db: Path, user_db: Path) -> NextReviewsResponse:
    con = duckdb.connect(str(build_db), read_only=True)
    try:
        row = con.execute("SELECT value FROM build_meta WHERE key = 'build_id'").fetchone()
        prices = PriceBook.from_build(con, str(row[0]) if row else "synthetic")
    finally:
        con.close()
    db = UserDatabase(user_db)
    with tempfile.TemporaryDirectory(prefix="glint-review-mock-") as tmp:
        room = Room(
            user_db=db, prices=prices,
            gateway=Gateway(replay_config(Path(tmp)), None, db),  # never called
            clock=ReplayClock(prices.calendar, prices.latest),
        )  # fmt: skip
        found = next_reviews(room)
    assert found is not None, "the fund mock has a fund"
    return NextReviewsResponse(
        build_id=prices.build_id, session=found.session,
        processed_through=found.processed_through, reviews=found.reviews, notes=found.notes,
    )  # fmt: skip


def export_mock(build_db: Path, user_db: Path, out: Path) -> Path:
    body = response(build_db, user_db).model_dump(mode="json")
    out.mkdir(parents=True, exist_ok=True)
    path = out / MOCK_FILE
    path.write_bytes(orjson.dumps(body, option=orjson.OPT_INDENT_2 | orjson.OPT_SORT_KEYS) + b"\n")
    return path
