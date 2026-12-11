"""Nebula's chats for mock mode: `web/mocks/nebula.json` (WT-71 step 7; the page is WT-72's).

`glint fixtures synthetic` calls `export_mocks`. It replays Nebula's recorded suite
(`glint.nebula.suite`, answered from the committed recordings in
`tests/fixtures/llm/nebula_chat_suite`) through the real loop and the real tools, and writes what
the API would answer, in the shapes `web/src/mocks/nebula.ts` reads:

- `options`: `GET /api/nebula/options`, from config.
- `conversations`: three saved chats. "What protects Adobe's margin?" answered on the frozen
  Adobe world; a screen on the synthetic world; and "Should I buy Adobe?" replayed under a
  reply cap low enough that it stops after its first steps, so there is a plain view with what
  the tools printed kept.
- `script`: the reply mock mode plays for any new message: the Adobe chat's steps and answer,
  what it cost, and for each plain view the page can show, its sentence and how many steps play
  before it. The reasons under `grounding_failed` are the check's own words for a planted
  figure, run against what that chat's tools printed.

Nothing calls a model: a missing recording fails the export. Ids and stamps are deterministic,
so regenerating the file changes nothing.

**Illustrative (principle 13).** The Adobe figures are real (filings and prices, frozen from
build 20261211T091610Z and trimmed), the synthetic companies are fictional, and Nebula's words
are a model's, recorded once. In mock mode the same reply plays whatever is asked, so the page
labels it illustrative; `_about` says the same in the file.
"""

import shutil
import tempfile
from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import orjson

from glint.agents.mock import replay_config
from glint.contracts.enums import ChatItemKind, ChatPlainReason, LlmSurface
from glint.contracts.llm import GroundingResult
from glint.contracts.nebula import (
    ChatModelOption,
    ConversationResponse,
    NebulaOptionsResponse,
)
from glint.contracts.user import ConversationItemRow
from glint.llm import grounding
from glint.llm.client import Gateway
from glint.llm.gateway import recordings_dir
from glint.llm.transport import ReplayTransport
from glint.nebula import loop, store, suite
from glint.nebula.world import SUITE, World, frozen_world, open_frozen
from glint.user.db import UserDatabase

MOCK_FILE = "nebula.json"
ABOUT = (
    "Illustrative (principle 13): exported by `glint fixtures synthetic` (glint.nebula.mock) "
    "from Nebula's recorded suite, replayed through the real loop and tools. The Adobe figures "
    "are real, frozen from build 20261211T091610Z and trimmed; the synthetic companies are "
    "fictional. Nebula's words are a model's, recorded once. Mock mode plays the same reply "
    "whatever is asked, so the page labels it Illustrative wherever it shows."
)
# The three chats: (id, the suite's chat, when it was "asked"). Ids and days are the ones the
# page's tests open and group by.
CHAT_IDS = ("0000000000000000000000000000c701", "0000000000000000000000000000c702")
PLAIN_ID = "0000000000000000000000000000c703"
ASKED = (
    datetime(2026, 12, 10, 14, 2, tzinfo=UTC),
    datetime(2026, 12, 9, 14, 2, tzinfo=UTC),
    datetime(2026, 12, 4, 14, 2, tzinfo=UTC),
)
STEP_SECONDS = 3  # between one stored row and the next. Plumbing: the stamps only have to order.
PLANTED = "Its operating margin is 41.0%, which the stock is undervalued for."
"""A sentence no tool printed, for the `grounding_failed` view's reasons: a figure and a verdict."""
CAP_TRIES = 12
"""How many reply caps the plain-view chat is tried under before giving up. Plumbing."""
# How many of the scripted steps play before each plain view the page can show. A reason not
# listed plays none: the reply never reached a tool.
STEPS_BEFORE = {
    ChatPlainReason.RUN_BUDGET: 2,
    ChatPlainReason.MODEL_ERROR: 1,
}
ALL_STEPS = (ChatPlainReason.GROUNDING_FAILED, ChatPlainReason.TOOL_ROUNDS)


def _ids(first: str, prefix: int) -> Callable[[], str]:
    """`first` for the chat's own id, then `prefix`-numbered ids for its turns and items."""
    state = {"n": 0}

    def make() -> str:
        state["n"] += 1
        return first if state["n"] == 1 else f"{prefix * 0x10000 + state['n']:032x}"

    return make


def _clock(start: datetime) -> Callable[[], str]:
    state = {"n": -1}

    def now() -> str:
        state["n"] += 1
        stamp = start + timedelta(seconds=STEP_SECONDS * state["n"])
        return stamp.isoformat(timespec="microseconds")

    return now


def _gateway(folder: Path, name: str, **changes: Any) -> Gateway:
    return Gateway(
        replace(replay_config(folder), **changes),
        ReplayTransport(recordings_dir(SUITE)),
        UserDatabase(folder / f"{name}-gateway.sqlite"),
        clock=lambda: ASKED[0],
    )


def _response(s: suite.Session, conversation_id: str) -> ConversationResponse:
    row, rows = s.read(conversation_id)
    return ConversationResponse(
        build_id=s.world.build.build_id,
        conversation=store.summary(row),
        items=[store.item(r) for r in rows],
    )


def _held(
    folder: Path,
    key: str,
    index: int,
    *,
    make: Callable[[Path], World] | None = None,
    **changes: Any,
) -> tuple[ConversationResponse, list[ConversationItemRow]]:
    """One of the suite's chats, replayed in its own world with the mock's ids and stamps."""
    chat_id = (*CHAT_IDS, PLAIN_ID)[index]
    with suite.session(
        _gateway(folder, f"chat{index}", **changes),
        suite.BY_KEY[key].world,
        folder / f"world{index}",
        make_id=_ids(chat_id, 0x701 + index),
        now=_clock(ASKED[index]),
        make=make,
    ) as s:
        conversation_id = s.run(key)
        return _response(s, conversation_id), s.read(conversation_id)[1]


def _capped(folder: Path, key: str, index: int) -> ConversationResponse:
    """The chat replayed under a reply cap at which it reads something and then stops: a plain
    view (`run_budget`) with its tool results kept, from the recording alone.

    A cap too low refuses the first round (no steps), one too high lets the reply answer, so the
    cap is found by halving between the two. The world is built once and copied for each try."""
    base = folder / "capped-base"
    frozen_world(base).close()
    low, high = 0.0, replay_config(folder).run_budget_usd
    for _ in range(CAP_TRIES):
        cap = round((low + high) / 2, 4)
        shutil.rmtree(folder / f"world{index}", ignore_errors=True)
        (folder / f"chat{index}-gateway.sqlite").unlink(missing_ok=True)
        shutil.copytree(base, folder / f"world{index}")
        response, _ = _held(folder, key, index, make=open_frozen, run_budget_usd=cap)
        end = response.items[-1]
        if end.answer is not None:
            high = cap
        elif any(i.kind is ChatItemKind.TOOL_RESULT for i in response.items):
            if end.plain is not None and end.plain.reason is ChatPlainReason.RUN_BUDGET:
                return response
            break
        else:
            low = cap
    raise RuntimeError(f"no reply cap stops the {key!r} chat between its steps")


def _plains(rows: list[ConversationItemRow], steps: int) -> dict[str, dict[str, Any]]:
    """Each plain view the page can show: its sentence and the steps that play before it."""
    rules = grounding.GroundingRules(
        surface=LlmSurface.RESEARCH,
        verdict_phrases=tuple(replay_config(Path()).verdict_phrases),
        resolve_ticker=None,
    )
    planted = loop.NebulaAnswer(
        notes="", text=PLANTED, cites=[], choices=[], unknowns=[], questions=[], actions=[]
    )
    reasons = grounding.check(planted, "\n".join(loop.source_text(rows)), rules)
    failed = GroundingResult(passed=False, attempts=2, reasons=reasons, fallback=True)
    out: dict[str, dict[str, Any]] = {}
    for reason in ChatPlainReason:
        body: dict[str, Any] = {
            "steps": steps if reason in ALL_STEPS else min(STEPS_BEFORE.get(reason, 0), steps),
            "message": loop.PLAIN_MESSAGES[reason],
        }
        if reason is ChatPlainReason.GROUNDING_FAILED:
            body["grounding"] = failed.model_dump(mode="json")
        out[reason.value] = body
    return out


def responses(folder: Path) -> dict[str, Any]:
    cfg = loop.chat_config()
    margin, margin_rows = _held(folder, "margin", 0)
    screen, _ = _held(folder, "screen", 1)
    capped = _capped(folder, "buy", 2)
    shown = {i.tool_call.call_id: i.tool_call for i in margin.items if i.tool_call is not None}
    steps = [
        {"call": shown[i.tool_result.call_id], "result": i.tool_result}
        for i in margin.items
        if i.tool_result is not None
    ]
    end = margin.items[-1]
    if end.answer is None:
        raise RuntimeError("the recorded Adobe chat no longer ends in an answer: record it again")
    options = NebulaOptionsResponse(
        build_id=margin.build_id,
        models=[ChatModelOption(id=m.id, label=m.label) for m in cfg.models],
        efforts=list(cfg.efforts),
        default_model=cfg.default_model,
        default_effort=cfg.default_effort,
        max_message_chars=cfg.max_message_chars,
        model_available=True,
    )
    body = {
        "_about": ABOUT,
        "options": options,
        "conversations": [margin, screen, capped],
        "script": {
            "steps": steps,
            "answer": end.answer,
            "build_id": margin.build_id,
            "cost_usd": end.cost_usd,
            "plains": _plains(margin_rows, len(steps)),
        },
    }
    return orjson.loads(orjson.dumps(body, default=_dump))


def _dump(value: object) -> object:
    dump = getattr(value, "model_dump", None)
    if dump is None:
        raise TypeError(type(value).__name__)
    return dump(mode="json")


def export_mocks(out: Path) -> None:
    with tempfile.TemporaryDirectory(prefix="glint-nebula-mock-") as tmp:
        body = responses(Path(tmp))
    out.mkdir(parents=True, exist_ok=True)
    (out / MOCK_FILE).write_bytes(
        orjson.dumps(body, option=orjson.OPT_INDENT_2 | orjson.OPT_SORT_KEYS) + b"\n"
    )
