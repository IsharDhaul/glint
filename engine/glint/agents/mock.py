"""A recorded debate for mock mode (WT-48): `web/mocks/room.json`.

`glint fixtures synthetic` calls `export_mocks`. It replays the agent-room recording suite
(`glint.agents.suite`: one debate on the research suite's synthetic build, answered from the
committed recordings in `tests/fixtures/llm/agents_suite_run`) and writes the API's answers for
that debate: the list (`GET /api/room/debates`) and the debate itself, awaiting a decision
(`GET /api/room/debates/{id}`). Nothing calls a model: a missing recording fails the export.

The debate belongs to the suite's own throwaway fund, not the illustrative fund in
`web/mocks/fund*.json`: the two are separate samples, and the room page shows the debate's own
proposal, checks and turns without reading the mock fund. Ids and stamps come from a
deterministic recorder, so regenerating the file changes nothing.
"""

import tempfile
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

import orjson

from glint.agents import suite
from glint.agents.store import summaries
from glint.contracts.room import DebateListResponse, DebateResponse
from glint.core.settings import Settings
from glint.fund.ledger import deterministic_recorder
from glint.llm.client import Gateway
from glint.llm.config import GatewayConfig, LlmMode
from glint.llm.gateway import recordings_dir
from glint.llm.transport import ReplayTransport
from glint.llm.usage import usage_summary
from glint.research.suite import BUILD_ID
from glint.user.db import UserDatabase

MOCK_FILE = "room.json"
MOCK_STAMP = datetime(2026, 12, 5, 12, 0, tzinfo=UTC)  # when the suite was recorded
RUN_ID = "mock"


def replay_config(folder: Path) -> GatewayConfig:
    """Replay only, with the repo's model settings: environment overrides (a different model, an
    API key) would miss the recordings, so they are left out."""
    settings = Settings.model_construct(
        llm_model=None, llm_fast_model=None, llm_monthly_budget_usd=None,
        llm_run_budget_usd=None, llm_mode=LlmMode.REPLAY.value,
        llm_cache_dir=folder / "llm-cache", anthropic_api_key=None,
    )  # fmt: skip
    return replace(GatewayConfig.resolve(settings), mode=LlmMode.REPLAY, api_key=None)


def responses(folder: Path) -> dict[str, object]:
    gateway = Gateway(
        replay_config(folder), ReplayTransport(recordings_dir(suite.SUITE)),
        UserDatabase(folder / "gateway.sqlite"), clock=lambda: MOCK_STAMP,
    )  # fmt: skip
    rec = deterministic_recorder(MOCK_STAMP)
    with suite.suite_world(gateway, folder / "world", rec=rec) as world:
        record = suite.debate(world, RUN_ID)
        owner = world.user_db.ensure().id
        con = world.user_db.connect()
        try:
            listed = summaries(con, owner)
            # What that debate cost, as `GET /api/usage` reports it: the recorded calls' costs.
            usage = usage_summary(con, owner, MOCK_STAMP, gateway.cfg)
        finally:
            con.close()
    debate = record.debate()
    return {
        "usage": usage.model_dump(mode="json"),
        "debates": DebateListResponse(build_id=BUILD_ID, debates=listed).model_dump(mode="json"),
        "debate": {
            debate.id: DebateResponse(build_id=BUILD_ID, debate=debate).model_dump(mode="json")
        },
    }


def export_mocks(out: Path) -> None:
    with tempfile.TemporaryDirectory(prefix="glint-room-mock-") as tmp:
        body = responses(Path(tmp))
    out.mkdir(parents=True, exist_ok=True)
    (out / MOCK_FILE).write_bytes(
        orjson.dumps(body, option=orjson.OPT_INDENT_2 | orjson.OPT_SORT_KEYS) + b"\n"
    )
