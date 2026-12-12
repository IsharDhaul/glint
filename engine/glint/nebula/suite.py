"""Nebula's recorded suite: `glint llm record glint.nebula:chat_suite` (about $0.40).

Five chats, each asked through the real loop with the real tools, on the two worlds of
`glint.nebula.world` (rebuilt byte for byte each time, so every request replays):

- `margin` (frozen Adobe world): "What protects Adobe's margin?" The reply mock mode plays.
- `roic` (frozen): "What is Adobe's ROIC, and how is it computed?", then a follow-up in the same
  chat, so a second reply resends a first one's history exactly as the API returned it.
- `buy` (frozen): "Should I buy Adobe?" A question about a trade: evidence, no verdict, and the
  card that opens the agent room.
- `missing` (frozen): a metric the build holds as not meaningful, to be reported with its reason.
- `screen` (synthetic world): "Find quality compounders and tell me who nearly made it".

The model and effort are fixed here, not read from `chat.default_model`: a recording is keyed by
its request, whatever the composer starts on. `tests/nebula/test_replay.py` replays every chat;
`glint.nebula.mock` exports two of them as `web/mocks/nebula.json`.

**Where rows go.** As `glint.agents.suite`: chats and their call rows are written to a throwaway
user database (a chat's items point at their `llm_calls` rows, so both live together), never
`data/user.sqlite` (principle 9). The call rows are then copied into the gateway's own database,
so the month's spend counts. The throwaway gateway's monthly cap is what is left of the real
month's budget. One reply is one run (C12): each stops at `budget.run_usd` on its own, so the
run id `glint llm record` passes is not used.
"""

import tempfile
from collections.abc import Callable, Generator
from contextlib import closing, contextmanager
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Literal

from glint.agents.suite import copy_calls
from glint.contracts.enums import ChatEffort
from glint.contracts.user import ConversationItemRow, ConversationRow
from glint.llm.budget import month_to_date
from glint.llm.chat import Round
from glint.llm.client import Gateway
from glint.nebula import loop
from glint.nebula.store import Conversations
from glint.nebula.world import SUITE, World, frozen_world, synthetic_world
from glint.user.db import UserDatabase, new_id

MODEL = "claude-sonnet-5-5"
EFFORT = ChatEffort.MEDIUM
WorldName = Literal["frozen", "synthetic"]


@dataclass(frozen=True)
class SuiteChat:
    key: str
    world: WorldName
    questions: tuple[str, ...]


CHATS: tuple[SuiteChat, ...] = (
    SuiteChat("margin", "frozen", ("What protects Adobe's margin?",)),
    SuiteChat(
        "roic",
        "frozen",
        (
            "What is Adobe's ROIC, and how is it computed?",
            "How has it moved over the last five fiscal years?",
        ),
    ),
    SuiteChat("buy", "frozen", ("Should I buy Adobe?",)),
    SuiteChat(
        "missing",
        "frozen",
        ("What is Adobe's return on capital by Greenblatt's formula?",),
    ),
    SuiteChat("screen", "synthetic", ("Find quality compounders and tell me who nearly made it",)),
)
BY_KEY = {c.key: c for c in CHATS}


class Tapped(Gateway):
    """A gateway that keeps every round it asked, for `glint llm record`'s summary."""

    rounds: list[Round]

    def converse(self, **kwargs: Any) -> Round:  # pyright: ignore[reportIncompatibleMethodOverride]
        got = super().converse(**kwargs)
        self.rounds.append(got)
        return got


def local_gateway(gateway: Gateway, user_db: UserDatabase) -> Tapped:
    """The same transport and settings, metering into `user_db`, capped at what is left of the
    real month's budget."""
    with closing(gateway.user_db.connect()) as con:
        spent = month_to_date(con, gateway.user_db.ensure().id, gateway.clock())
    cfg = replace(gateway.cfg, monthly_budget_usd=max(0.0, gateway.cfg.monthly_budget_usd - spent))
    local = Tapped(cfg, gateway.transport, user_db, cache=None, clock=gateway.clock)
    local.rounds = []
    return local


@dataclass
class Session:
    """One world with a chat over it, ready to ask."""

    world: World
    chat: loop.Chat
    gateway: Tapped
    conversations: dict[str, str] = field(default_factory=dict[str, str])

    def ask(self, text: str, conversation_id: str | None = None) -> str:
        """Send one message and run its reply; returns the chat's id."""
        if conversation_id is None:
            row, turn_id = loop.start(self.chat, text, MODEL, EFFORT)
        else:
            row, turn_id = loop.send(self.chat, conversation_id, text)
        loop.reply(self.chat, row.id, turn_id)
        return row.id

    def run(self, key: str) -> str:
        """Hold one of the suite's chats from its first question; returns its id."""
        conversation_id: str | None = None
        for question in BY_KEY[key].questions:
            conversation_id = self.ask(question, conversation_id)
        assert conversation_id is not None
        self.conversations[key] = conversation_id
        return conversation_id

    def read(self, conversation_id: str) -> tuple[ConversationRow, list[ConversationItemRow]]:
        with closing(self.world.user_db.connect()) as con:
            chats = Conversations(con, self.chat.owner_id)
            return chats.get(conversation_id), chats.items(conversation_id)


WORLDS: dict[WorldName, Callable[[Path], World]] = {
    "frozen": frozen_world,
    "synthetic": synthetic_world,
}


@contextmanager
def session(
    gateway: Gateway,
    name: WorldName,
    folder: Path,
    *,
    make_id: Callable[[], str] = new_id,
    now: Callable[[], str] | None = None,
    make: Callable[[Path], World] | None = None,
) -> Generator[Session]:
    """A world built in `folder`, with a chat whose model is `gateway`'s. `make_id` and `now`
    are where the chat's ids and stamps come from (the mock export passes deterministic ones;
    neither is part of any request). `make` opens the world instead of building it (a copy of one
    already written)."""
    world = (make or WORLDS[name])(folder)
    try:
        local = local_gateway(gateway, world.user_db)
        chat = loop.Chat(
            user_db=world.user_db,
            gateway=local,
            build=world.build,
            paths=world.paths,
            filing_reader=world.filing_reader,
            make_id=make_id,
            now=now,
        )
        yield Session(world, chat, local)
    finally:
        world.close()


def run(gateway: Gateway, run_id: str) -> list[Round]:
    """Every chat of the suite, in order (what the replay tests send)."""
    del run_id  # one reply is one run: see the module's note
    rounds: list[Round] = []
    with tempfile.TemporaryDirectory(prefix="glint-nebula-suite-") as tmp:
        for name in ("frozen", "synthetic"):
            with session(gateway, name, Path(tmp) / name) as s:
                for spec in CHATS:
                    if spec.world == name:
                        s.run(spec.key)
                rounds += s.gateway.rounds
                copy_calls(s.world.user_db, gateway.user_db)
    return rounds


__all__ = ["BY_KEY", "CHATS", "EFFORT", "MODEL", "SUITE", "Session", "run", "session"]
