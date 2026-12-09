"""The research reports the agent room's recorded debates read, for mock mode (WT-60).

A turn stores the keys of the claims it cites; a claim's value, period and accession live in the
report the debate read. Mock mode serves those two reports from web/mocks/room_reports.json so a
tool row can open a cited figure down to its accession:

- the synthetic suite debate's plain report, rebuilt exactly as `glint.agents.mock` builds it;
- the first live debate's ADBE report, from its frozen world (engine/tests/fixtures/llm).

Run from web/:  uv run --project ../engine python scripts/room-reports.py
It reads the engine's fixtures and recordings only: no network, no model call, no data dir.
"""

import tempfile
from contextlib import closing
from pathlib import Path

import orjson

from glint.agents import live, suite
from glint.agents.mock import MOCK_STAMP, replay_config
from glint.contracts.research import ResearchResponse
from glint.fund.ledger import deterministic_recorder
from glint.llm.client import Gateway
from glint.llm.gateway import recordings_dir
from glint.llm.transport import ReplayTransport
from glint.research.store import get_report
from glint.user.db import UserDatabase

OUT = Path(__file__).resolve().parents[1] / "mocks" / "room_reports.json"


def suite_report(folder: Path) -> ResearchResponse:
    gateway = Gateway(
        replay_config(folder), ReplayTransport(recordings_dir(suite.SUITE)),
        UserDatabase(folder / "gateway.sqlite"), clock=lambda: MOCK_STAMP,
    )  # fmt: skip
    with suite.suite_world(gateway, folder / "world", rec=deterministic_recorder(MOCK_STAMP)) as w:
        owner = w.user_db.ensure().id
        with closing(w.user_db.connect()) as con:
            row = con.execute("SELECT id FROM research_reports WHERE owner_id = ?", [owner]).fetchone()
            report = get_report(con, owner, str(row[0])) if row else None
    if report is None:
        raise SystemExit("the suite world holds no report")
    return ResearchResponse(build_id=report.build_id, report=report)


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="glint-room-reports-") as tmp:
        syn = suite_report(Path(tmp))
    adbe = live.load_world().report
    body = {
        r.report.id: r.model_dump(mode="json")
        for r in (syn, ResearchResponse(build_id=adbe.build_id, report=adbe))
    }
    OUT.write_bytes(orjson.dumps(body, option=orjson.OPT_INDENT_2 | orjson.OPT_SORT_KEYS) + b"\n")
    print(f"wrote {OUT} ({', '.join(f'{v["report"]["ticker"]} {k}' for k, v in body.items())})")


if __name__ == "__main__":
    main()
