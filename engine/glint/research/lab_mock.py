"""The Lab's recorded written report (WT-49): `web/mocks/lab.json`.

`glint fixtures synthetic` calls `export_mocks`. It replays the research recording suite
(`glint.research.suite`: one company of a deterministic synthetic build, answered from the
committed recordings in `tests/fixtures/llm/research_suite_run`) through `make_report`, exactly
as the tests do, and writes the report the API would return, with what the calls cost on the
gateway's own meter. Nothing calls a model: a missing recording fails the export.

The Lab page replays this file as a preview of asking for a written report from the page. It is
a model's words about a synthetic company, and the page labels it so.
"""

import itertools
import tempfile
from contextlib import closing
from pathlib import Path

import duckdb
import orjson

from glint.agents.mock import MOCK_STAMP, replay_config
from glint.contracts.config import load_valuation
from glint.contracts.metrics import load_registry
from glint.contracts.research import ResearchResponse
from glint.llm.client import Gateway
from glint.llm.gateway import recordings_dir
from glint.llm.transport import ReplayTransport
from glint.llm.usage import usage_summary
from glint.research.service import make_report
from glint.research.suite import BUILD_ID, NO_FILING, SUITE, synthetic_tickers, write_suite_build
from glint.user.db import UserDatabase

MOCK_FILE = "lab.json"


def responses(folder: Path) -> dict[str, object]:
    path = folder / "suite.duckdb"
    cik = write_suite_build(path)
    user_db = UserDatabase(folder / "user.sqlite")
    owner = user_db.ensure().id
    gateway = Gateway(
        replay_config(folder), ReplayTransport(recordings_dir(SUITE)), user_db,
        clock=lambda: MOCK_STAMP,
    )  # fmt: skip
    known = synthetic_tickers(path)
    ids = itertools.count()
    with duckdb.connect(str(path), read_only=True) as cur:
        made = make_report(
            cur, cik, registry=load_registry(treat_all_as_live=True), build_id=BUILD_ID,
            valuation=load_valuation(), filing=None, filing_null_reason=NO_FILING,
            user_db=user_db, gateway=gateway, tickers=lambda t: t in known,
            clock=lambda: MOCK_STAMP, make_id=lambda: f"lab-{next(ids):04d}",
        )  # fmt: skip
    with closing(user_db.connect()) as con:
        usage = usage_summary(con, owner, MOCK_STAMP, gateway.cfg)
    report = ResearchResponse(build_id=BUILD_ID, report=made.report)
    return {
        "written_report": report.model_dump(mode="json"),
        "written_report_usage": usage.model_dump(mode="json"),
    }


def export_mocks(out: Path) -> None:
    with tempfile.TemporaryDirectory(prefix="glint-lab-mock-") as tmp:
        body = responses(Path(tmp))
    out.mkdir(parents=True, exist_ok=True)
    (out / MOCK_FILE).write_bytes(
        orjson.dumps(body, option=orjson.OPT_INDENT_2 | orjson.OPT_SORT_KEYS) + b"\n"
    )
