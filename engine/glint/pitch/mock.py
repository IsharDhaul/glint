"""Sample pitches for mock mode (WT-32): `web/mocks/pitch.json`.

`glint fixtures synthetic` calls `export_mocks` after the research mocks. For one synthetic
company it makes the same plain report the research mock holds (same ids: the same calls with
the same clock and id counter), starts a throwaway all-cash fund so there is a mandate to size
against, and makes a long and a short plain pitch. The file holds the API's answers: the list
and each pitch. No model; fixed ids and stamps, so it regenerates byte for byte.
"""

import tempfile
from collections.abc import Sequence
from contextlib import closing
from pathlib import Path

import duckdb
import orjson

from glint.api.search import SearchIndex
from glint.contracts.enums import Direction
from glint.contracts.pitch import PitchListResponse, PitchResponse
from glint.core.paths import Paths
from glint.fund import engine
from glint.fund import store as funds
from glint.fund.ledger import deterministic_recorder
from glint.fund.prices import PriceBook
from glint.pitch import service
from glint.research import mock as research_mock
from glint.research.service import report_on_build
from glint.user.db import UserDatabase

MOCK_FILE = "pitch.json"
IDS = {Direction.LONG: "mock-pitch-long", Direction.SHORT: "mock-pitch-short"}


def ids_for(ticker: str, first: bool) -> dict[Direction, str]:
    """The first company's pitches keep their ids; another's carry its ticker."""
    if first:
        return IDS
    return {d: f"mock-pitch-{ticker.lower()}-{d.value}" for d in IDS}


def responses(build_db: Path, ticker: str, also: Sequence[str] = ()) -> dict[str, object]:
    """`ticker`'s long and short pitch, listed, then each of `also`'s, served by id but not
    listed (the list is the page's sample: one company's two pitches)."""
    with tempfile.TemporaryDirectory() as tmp, duckdb.connect(str(build_db), read_only=True) as con:
        row = con.execute("SELECT value FROM build_meta WHERE key = 'build_id'").fetchone()
        build_id = str(row[0]) if row else "synthetic"
        user_db = UserDatabase(Path(tmp) / "user.sqlite")
        owner = user_db.ensure().id
        index = SearchIndex.from_connection(con)
        reports: dict[str, str] = {}
        for t in (ticker, *also):
            counter = iter(range(1_000_000))
            made = report_on_build(
                con, t, build_id=build_id, synthetic=True, index=index,
                paths=Paths(raw_dir=Path(tmp) / "raw", db_dir=Path(tmp)), user_db=user_db,
                gateway=None, no_llm=True, clock=lambda: research_mock.CREATED,
                make_id=lambda t=t, c=counter: f"mock-{t.lower()}-{next(c):04d}",
            )  # fmt: skip
            reports[t] = made.report.id
        prices = PriceBook.from_build(con, build_id)
        rec = deterministic_recorder(research_mock.CREATED)
        pitches: dict[str, object] = {}
        with closing(user_db.connect()) as ucon:
            fund = funds.start(ucon, owner, inception=prices.latest, rec=rec)
            engine.advance(ucon, owner, fund.id, prices, prices.latest, rec=rec)
            for t, report_id in reports.items():
                for direction, pid in ids_for(t, t == ticker).items():
                    p = service.make_pitch(
                        ucon, owner, report_id, direction, prices=prices,
                        clock=lambda: research_mock.CREATED, make_id=lambda pid=pid: pid,
                    )  # fmt: skip
                    pitches[p.id] = PitchResponse(build_id=build_id, pitch=p).model_dump(
                        mode="json"
                    )
            first = set(IDS.values())
            listed = [x for x in service.list_pitches(ucon, owner) if x.id in first]
    return {
        "list": PitchListResponse(build_id=build_id, pitches=listed).model_dump(mode="json"),
        "pitches": pitches,
    }


def export_mocks(build_db: Path, ticker: str, out: Path, also: Sequence[str] = ()) -> None:
    out.mkdir(parents=True, exist_ok=True)
    (out / MOCK_FILE).write_bytes(
        orjson.dumps(
            responses(build_db, ticker, also), option=orjson.OPT_INDENT_2 | orjson.OPT_SORT_KEYS
        )
        + b"\n"
    )
