"""Recorded debates for mock mode (WT-48): `web/mocks/room.json`.

`glint fixtures synthetic` calls `export_mocks`. It replays the agent-room recording suite
(`glint.agents.suite`: the suite company's debate on the research suite's synthetic build,
answered from the committed recordings in `tests/fixtures/llm/agents_suite_run`) and writes the
API's answers for that debate: the list (`GET /api/room/debates`) and the debate itself
(`GET /api/room/debates/{id}`). Nothing calls a model: a missing recording fails the export.

The debate belongs to the suite's own throwaway fund, not the illustrative fund in
`web/mocks/fund*.json`: the two are separate samples, and the room page shows the debate's own
proposal, checks and turns without reading the mock fund. Ids and stamps come from a
deterministic recorder, so regenerating the file changes nothing.

It also holds the first live debate, replayed (WT-54, `glint.agents.live`: ADBE on its frozen
world, answered from `tests/fixtures/llm/agents_live_run`). That one is served by its id only, not
listed: the list is the synthetic fund's, and the live debate belongs to another fund on another
build. Its figures are real (filings and prices, trimmed), so under mock mode's synthetic banner
the page labels them real and names the research report they come from, as the mock AAPL filing
is labelled real; its prose is labelled a model's, as in every debate.

**Since WT-64 both debates end with no action** under the configured threshold: the synthetic
one by the analyst's own answer (the suite company's figures conflict), the ADBE one forced by
code at the revision. Neither awaits a decision. The web's mock handlers were written for a
listed debate that does (`web/src/mocks/room.ts`), so the committed `web/mocks/room.json` still
holds the prompt-2 debates until WT-69 redoes the room mock: after `glint fixtures synthetic`,
restore that file (docs/decisions/WT-64.md). `live.debate(..., abstain=False)` replays a debate
that awaits a decision, if the mock should carry one.

**A decided debate** (`decided`, CONTRACT after WT-54): the live debate replayed with the
abstention rule off, then approved at the PM's size through the engine's own `decide`, so the
paper broker places the order and sets its fill session by its rule. It shows a debate's `order`
and `report_build_id`. The approval is the export's, not a person's, and its reason says so. It
sits under its own key, served by id and not listed, so the room's list is unchanged until WT-69
lists it; `glint fixtures synthetic` writes it, and it is kept when room.json is restored.
"""

import tempfile
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

import orjson

from glint.agents import live, suite
from glint.agents.debate import decide
from glint.agents.store import summaries
from glint.contracts.enums import DecisionOutcome
from glint.contracts.room import DebateListResponse, DebateResponse
from glint.core.settings import Settings
from glint.fund.ledger import Recorder, deterministic_recorder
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
    replayed = live_debate(folder)
    approved = decided_debate(folder)
    return {
        "decided": {approved.debate.id: approved.model_dump(mode="json")},
        "usage": usage.model_dump(mode="json"),
        "debates": DebateListResponse(build_id=BUILD_ID, debates=listed).model_dump(mode="json"),
        "debate": {
            debate.id: DebateResponse(build_id=BUILD_ID, debate=debate).model_dump(mode="json"),
            replayed.debate.id: replayed.model_dump(mode="json"),
        },
    }


LIVE_STAMP = datetime(2026, 12, 7, 23, 0, tzinfo=UTC)  # when the live suite was recorded
LIVE_ID_START = 10**9  # its ids follow on from the synthetic debate's, never colliding


def _ids_from(rec: Recorder, first: int) -> Recorder:
    """The same stamps, with ids counting up from `first`."""
    counter = iter(range(first, 10**12))
    return Recorder(now=rec.now, new_id=lambda: f"{next(counter):032x}")


def live_debate(folder: Path) -> DebateResponse:
    """The first live debate, replayed on its frozen world under the configured threshold."""
    gateway = Gateway(
        replay_config(folder), ReplayTransport(recordings_dir(live.SUITE)),
        UserDatabase(folder / "live-gateway.sqlite"), clock=lambda: LIVE_STAMP,
    )  # fmt: skip
    rec = _ids_from(deterministic_recorder(LIVE_STAMP), LIVE_ID_START)
    (folder / "live").mkdir()
    with live.live_world(gateway, folder / "live", rec=rec) as (world, room):
        record = live.debate(world, room, RUN_ID)
    return DebateResponse(build_id=world.build_id, debate=record.debate())


DECIDED_ID_START = 2 * 10**9  # after the live debate's ids, never colliding
DECIDED_ACTOR = "mock-export"  # fixed (an owner id is random) and never a person
DECIDED_REASON = "Illustrative: approved by the mock export at the PM's size, not by a person."


def decided_debate(folder: Path) -> DebateResponse:
    """The live debate replayed to "Your decision" (abstention off), then approved through the
    engine: its order and fill session are the paper broker's."""
    gateway = Gateway(
        replay_config(folder), ReplayTransport(recordings_dir(live.SUITE)),
        UserDatabase(folder / "decided-gateway.sqlite"), clock=lambda: LIVE_STAMP,
    )  # fmt: skip
    rec = _ids_from(deterministic_recorder(LIVE_STAMP), DECIDED_ID_START)
    (folder / "decided").mkdir()
    with live.live_world(gateway, folder / "decided", rec=rec) as (world, room):
        record = live.debate(world, room, RUN_ID, abstain=False)
        done = decide(
            room, record.proposal.id, DecisionOutcome.APPROVE, reason=DECIDED_REASON,
            actor=DECIDED_ACTOR,
        )  # fmt: skip
    return DebateResponse(build_id=world.build_id, debate=done.debate())


def export_mocks(out: Path) -> None:
    with tempfile.TemporaryDirectory(prefix="glint-room-mock-") as tmp:
        body = responses(Path(tmp))
    out.mkdir(parents=True, exist_ok=True)
    (out / MOCK_FILE).write_bytes(
        orjson.dumps(body, option=orjson.OPT_INDENT_2 | orjson.OPT_SORT_KEYS) + b"\n"
    )
