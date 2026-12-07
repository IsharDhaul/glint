"""The pitch recording suite: `glint llm record glint.pitch.suite:run` (costs about $0.12).

A long and a short written pitch for the research suite's company (a deterministic synthetic
build, seed 7, `research.suite`), each from a plain report stored in a throwaway database: five
section calls a pitch, ten in all, byte-identical every time. The tests replay them through
`service.write_pitch` (`tests/pitch/test_written.py`), and the mock pitches are made from them
(`pitch.mock`). Nothing here is real data: "Synthetic Co" names, SYN tickers, made-up accessions.

The gateway meters to the real user database, as every recording does; the pitches themselves
are stored only in the throwaway one.
"""

import tempfile
from collections.abc import Callable, Generator, Iterator
from contextlib import closing, contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import duckdb

from glint.contracts.config import load_valuation
from glint.contracts.enums import Direction
from glint.contracts.metrics import load_registry
from glint.llm.client import Completion, Gateway
from glint.pitch.service import WrittenPitch, write_pitch
from glint.research.service import make_report
from glint.research.suite import BUILD_ID, NO_FILING, synthetic_tickers, write_suite_build
from glint.user.db import UserDatabase, new_id

REPORT_CLOCK = datetime(2026, 12, 7, 12, 0, tzinfo=UTC)
DIRECTIONS = (Direction.LONG, Direction.SHORT)


@dataclass(frozen=True)
class SuiteWorld:
    user_db: UserDatabase
    owner_id: str
    report_id: str
    known: set[str]  # the build's tickers: the grounding resolver


@contextmanager
def suite_world(folder: Path, *, make_id: Callable[[], str] = new_id) -> Generator[SuiteWorld]:
    """The suite company's plain report, stored in a throwaway user database in `folder`."""
    path = folder / "suite.duckdb"
    cik = write_suite_build(path)
    cur = duckdb.connect(str(path), read_only=True)
    try:
        user_db = UserDatabase(folder / "user.sqlite")
        owner = user_db.ensure().id
        made = make_report(
            cur, cik, registry=load_registry(treat_all_as_live=True), build_id=BUILD_ID,
            valuation=load_valuation(), filing=None, filing_null_reason=NO_FILING,
            user_db=user_db, gateway=None, tickers=None, no_llm=True,
            clock=lambda: REPORT_CLOCK, make_id=make_id,
        )  # fmt: skip
        yield SuiteWorld(user_db, owner, made.report.id, synthetic_tickers(path))
    finally:
        cur.close()


def write_both(
    gateway: Gateway,
    world: SuiteWorld,
    *,
    run_id: str | None = None,
    clock: Callable[[], datetime] = lambda: REPORT_CLOCK,
    make_id: Callable[[], str] = new_id,
) -> Iterator[WrittenPitch]:
    """The long pitch, then the short one (what the replay tests send)."""
    for direction in DIRECTIONS:
        with closing(world.user_db.connect()) as con:
            yield write_pitch(
                con, world.owner_id, world.report_id, direction, prices=None, gateway=gateway,
                tickers=lambda t: t in world.known, run_id=run_id, clock=clock, make_id=make_id,
            )  # fmt: skip


def run(gateway: Gateway, run_id: str) -> list[Completion[Any]]:
    """The ten section calls, under the recording's one run id (one $1.00 cap)."""
    with tempfile.TemporaryDirectory() as tmp, suite_world(Path(tmp)) as world:
        return [c for w in write_both(gateway, world, run_id=run_id) for c in w.writing.completions]
