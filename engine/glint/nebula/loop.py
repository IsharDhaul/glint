"""One reply in a saved chat (docs/nebula/CHAT.md §3): the tool loop, grounding, plain views.

    chat = Chat(user_db=db, gateway=gateway, build=build, paths=paths, cfg=chat_config())
    row, turn_id = start(chat, "What protects Adobe's margin?", model=None, effort=None)
    reply(chat, row.id, turn_id)     # on the job runner; every step is a stored item

A reply asks the model at most `chat.max_tool_rounds` times. Each round is either tool calls
(run here, in the order asked, and answered together in one message) or the answer's JSON. The
answer is checked before it is stored: `grounding.check` under the research surface's rules,
against everything a tool printed in the chat, the context blocks and the person's own words,
plus the chat's own checks (every cited id exists). One retry carries the reasons; a second
failure stores the plain view instead, with the reasons and the tool results kept. Text that has
not passed the check is never stored where the page reads it (C1, principle 10).

**History is replayed, never rebuilt.** Each item keeps its share of the conversation as the API
had it (`api_json`), and `history` joins them back in order, so an assistant turn (thinking blocks
included) goes back exactly as it came (docs/decisions/WT-70.md). A user message is stored with
the `<context>` block it was sent with, so what changes between replies never touches `system`.
"""

import hashlib
import json
import logging
import re
import threading
from collections.abc import Callable, Sequence
from contextlib import closing
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal, cast

from pydantic import BaseModel, Field, ValidationError

from glint.api.build import Build
from glint.contracts.config import LlmChat, load_llm
from glint.contracts.enums import (
    ChatEffort,
    ChatItemKind,
    ChatPlainReason,
    ChatStatus,
    LlmSurface,
)
from glint.contracts.llm import GroundingResult
from glint.contracts.nebula import (
    ChatAction,
    ChatAnswer,
    ChatPlain,
    ChatToolCall,
    ChatToolResult,
    ChatUserMessage,
)
from glint.contracts.user import ConversationItemRow, ConversationRow
from glint.core.errors import GlintError
from glint.core.paths import Paths
from glint.fund import store as funds
from glint.llm import grounding
from glint.llm.chat import Round, without_thinking
from glint.llm.client import Gateway
from glint.llm.prompts import Prompt, load_prompt
from glint.llm.reasons import PlainReason
from glint.llm.transport import canonical
from glint.nebula import tools as toolbox
from glint.nebula.store import ConversationBusyError, Conversations, title_from
from glint.nebula.tools.base import SYNTHETIC_NOTICE, FilingReader, Ids, ToolContext, ToolOutput
from glint.scorecard.read import read_only
from glint.user.db import UserDatabase, new_id
from glint.user.repos import NotFoundError

log = logging.getLogger(__name__)

PROMPT_PATH = Path(__file__).parent / "prompts" / "chat.md"
MAX_ACTIONS = 5  # as the brief tells the model; the page lays the cards out in one row


class ChatError(GlintError):
    """A message that can't be taken as given (too long, a model or effort not offered)."""

    code = "INVALID_REQUEST"

    def __init__(self, message: str, where: str) -> None:
        super().__init__(message)
        self.where = where


# --- the answer the model writes -----------------------------------------------------------------


class ActionAsk(BaseModel):
    """A next step the model proposes. Code builds the card (its link, label and cost)."""

    kind: Literal[
        "open_research",
        "open_filing",
        "open_screener",
        "open_pitch",
        "open_room",
        "generate_report",
    ]
    ticker: str | None = Field(
        description="The company the step is about, by ticker; null when it is not about one"
    )


class NebulaAnswer(BaseModel):
    """Nebula's answer, as the model writes it. Part of the cached prefix of every request and of
    every recording's key: changing a field or a description here is a new prompt version."""

    notes: str = Field(
        description="Two or three sentences to yourself before you answer: what the tools "
        "printed that bears on the question, and what is still missing. Never shown to the "
        "person. Write the answer itself in `text`"
    )
    text: str = Field(
        description="The answer in plain prose: what was asked first, then the evidence, in "
        "short paragraphs separated by blank lines. Every figure exactly as a tool printed it"
    )
    cites: list[str] = Field(
        description="The id of every figure and excerpt the prose rests on, e.g. f12, e3"
    )
    choices: list[str] = Field(
        description="What you chose that no tool gave you, one sentence each; empty if nothing"
    )
    unknowns: list[str] = Field(description="What you don't know, one sentence each")
    questions: list[str] = Field(description="Questions this raises, one sentence each")
    actions: list[ActionAsk] = Field(description="Next steps as cards, at most five")


# --- what a reply needs --------------------------------------------------------------------------


def chat_prompt() -> Prompt:
    """The brief, versioned by everything a chat's thinking is tied to: its own text, Glint's
    grounding rules, the tools as sent and the answer's schema. A change to any of them is a new
    version in `llm_calls`, which is how a later reply knows a chat was started under another
    (see `_under_another_brief`). The version is never part of a request."""
    prompt = load_prompt(PROMPT_PATH)
    sent = [t.param() for t in sorted(toolbox.specs(), key=lambda t: t.name)]
    digest = hashlib.sha256(
        canonical({"tools": sent, "answer": NebulaAnswer.model_json_schema()}).encode()
    ).hexdigest()[:8]
    return Prompt(prompt.name, f"{prompt.version}+tools.{digest}", prompt.system)


def chat_config() -> LlmChat:
    cfg = load_llm().chat
    if cfg is None:
        raise GlintError("config/llm.yaml has no `chat` block: Nebula's chat is not set up")
    return cfg


@dataclass
class Chat:
    """Everything one reply reads and writes. `make_id` and `now` are the store's (ids, stamps);
    the mock export passes deterministic ones."""

    user_db: UserDatabase
    gateway: Gateway
    build: Build
    paths: Paths
    cfg: LlmChat = field(default_factory=chat_config)
    filing_reader: FilingReader | None = None
    make_id: Callable[[], str] = new_id
    now: Callable[[], str] | None = None
    prompt: Prompt = field(default_factory=chat_prompt)

    @property
    def owner_id(self) -> str:
        return self.user_db.ensure().id

    def conversations(self, con: Any) -> Conversations:
        if self.now is None:
            return Conversations(con, self.owner_id, make_id=self.make_id)
        return Conversations(con, self.owner_id, make_id=self.make_id, now=self.now)


PLAIN_MESSAGES: dict[ChatPlainReason, str] = {
    ChatPlainReason.NO_API_KEY: (
        "No model key is set, so Nebula can't write an answer. Set ANTHROPIC_API_KEY to turn "
        "it on. Glint's pages work without one."
    ),
    ChatPlainReason.MONTHLY_BUDGET: (
        "This month's model budget is spent, so Nebula didn't call a model. It resets at the "
        "start of next month; the budget is set in config/llm.yaml."
    ),
    ChatPlainReason.RUN_BUDGET: (
        "This reply reached the cap on what one reply may spend, so it stopped before an "
        "answer. What the tools printed is kept. Ask again, or ask something narrower."
    ),
    ChatPlainReason.UNPRICED: (
        "The model picked has no price in config/llm.yaml for a request this size, so Glint "
        "won't call it. Pick another model."
    ),
    ChatPlainReason.REFUSAL: (
        "The model declined to answer this, so there is nothing to show. What the tools "
        "printed is kept. Asking in another way may work."
    ),
    ChatPlainReason.MODEL_ERROR: (
        "The model call failed, so there is no answer. What the tools printed is kept. Try again."
    ),
    ChatPlainReason.GROUNDING_FAILED: (
        "The answer held a figure or a phrase that couldn't be traced to what the tools "
        "printed, so it is withheld. What the tools printed is kept, with the reasons."
    ),
    ChatPlainReason.TOOL_ROUNDS: (
        "Nebula used every step one reply may take without reaching an answer. What it read "
        "is kept. A narrower question needs fewer steps."
    ),
    ChatPlainReason.TOO_LONG: (
        "This chat has grown too long to send to the model again. Start a new chat; this one "
        "stays saved."
    ),
}
INTERRUPTED = "The last reply was interrupted before it finished, so it has no answer."
ALREADY_READ = (
    "Already read in this reply: {tool} was called with this same input above, and the build "
    "does not change. It was not run again. Do not call a tool to mark time: if you have what "
    "the question needs, write the answer now, in the JSON format."
)
REFUSED_LABEL = "A step that was not run"
REFUSED_ERROR = "Not run: its input held a verdict word"
VERDICT_INPUT = (
    "Not run: the input holds the verdict phrase “{phrase}”. A tool's input is shown to the "
    "person as a step, and research describes and asks; it doesn't judge. Name what to look up "
    "or what the screen filters on, without that word, and call the tool again if you need it."
)
"""What a repeated identical call gets back. A model that may only answer in JSON sometimes
repeats a cheap call instead of answering; each repeat costs one of the reply's few rounds, so
the loop says so instead of printing the same figures under new ids."""

_GATEWAY_REASONS: dict[PlainReason, ChatPlainReason] = {
    PlainReason.NO_API_KEY: ChatPlainReason.NO_API_KEY,
    PlainReason.MONTHLY_BUDGET: ChatPlainReason.MONTHLY_BUDGET,
    PlainReason.RUN_BUDGET: ChatPlainReason.RUN_BUDGET,
    PlainReason.UNPRICED: ChatPlainReason.UNPRICED,
    PlainReason.REFUSAL: ChatPlainReason.REFUSAL,
    PlainReason.MODEL_ERROR: ChatPlainReason.MODEL_ERROR,
}


# --- the conversation as the API has it ----------------------------------------------------------

Message = dict[str, Any]


def context_block(chat: Chat) -> str:
    """What changes between replies, in a block of its own before the person's words: the
    build, how fresh it is, and whether a fund exists. Never in `system` (WT-70). It carries the
    as-of dates and no other figure: counts come from `build_meta`, where they have ids."""
    build = chat.build
    fundamentals = (build.meta.get("as_of_fundamentals") or "")[:10] or "not recorded"
    prices = (build.meta.get("as_of_prices") or "")[:10] or "not recorded"
    lines = [
        f"Build {build.build_id}. Filings as of {fundamentals}; prices as of {prices}, the "
        "last close the build holds. Treat these dates as now."
    ]
    if build.synthetic:
        lines.append(SYNTHETIC_NOTICE)
    with closing(read_only(chat.user_db.path)) as con:
        has_fund = funds.current(con, chat.owner_id) is not None
    lines.append(
        "A paper fund exists: fund_state, mandate and ledger read it."
        if has_fund
        else "No paper fund exists yet."
    )
    return "<context>\n" + "\n".join(lines) + "\n</context>"


NEW_REPLY = "A new reply starts here, with all of its rounds."
"""Sent before a message that follows a reply which stopped after tool results (a cap, the round
limit): the last thing in the history is then that reply's countdown ("Rounds left: one…"), which
is no longer true."""


def user_message(context: str, text: str, *, after_results: bool = False) -> Message:
    blocks = [{"type": "text", "text": context}, {"type": "text", "text": text}]
    if after_results:
        blocks.insert(0, {"type": "text", "text": NEW_REPLY})
    return {"role": "user", "content": blocks}


def history(rows: Sequence[ConversationItemRow]) -> list[Message]:
    """The stored items as the messages to send: each item's share in order, neighbours with one
    role joined into one message, exactly as the API had them.

    A tool call left without its result (a reply cut off mid-step) gets one saying so: a tool
    call with no result is a request the API refuses."""
    out: list[Message] = []

    def add(message: Message) -> None:
        content = list(cast(list[Any], message["content"]))
        if out and out[-1]["role"] == message["role"]:
            out[-1]["content"].extend(content)
        else:
            out.append({"role": message["role"], "content": content})

    for row in rows:
        api = row.api_json
        if api is None:
            continue
        for earlier in cast(list[Message], api.get("before", [])):
            add(earlier)
        add({"role": api["role"], "content": api["content"]})
    return _answer_open_calls(out)


def _answer_open_calls(messages: list[Message]) -> list[Message]:
    fixed: list[Message] = []
    for i, m in enumerate(messages):
        fixed.append(m)
        if m["role"] != "assistant":
            continue
        asked = [b["id"] for b in m["content"] if b.get("type") == "tool_use"]
        if not asked:
            continue
        following = messages[i + 1] if i + 1 < len(messages) else None
        answers = following is not None and following["role"] == "user"
        blocks = cast(list[dict[str, Any]], following["content"]) if following and answers else []
        answered = {str(b.get("tool_use_id")) for b in blocks if b.get("type") == "tool_result"}
        missing = [
            {
                "type": "tool_result",
                "tool_use_id": call_id,
                "content": "The tool did not finish: the reply was interrupted.",
                "is_error": True,
            }
            for call_id in asked
            if call_id not in answered
        ]
        if not missing:
            continue
        if following is not None and answers:
            following["content"][:0] = missing
        else:
            fixed.append({"role": "user", "content": missing})
    return fixed


def source_text(rows: Sequence[ConversationItemRow]) -> list[str]:
    """What grounding may trace a figure to: every tool result's text, every context block and
    the person's own messages. Never the model's own turns, and never a correction (which
    quotes the figures it rejected)."""
    parts: list[str] = []
    for row in rows:
        if row.api_json is None or row.kind not in (ChatItemKind.USER, ChatItemKind.TOOL_RESULT):
            continue
        for block in cast(list[dict[str, Any]], row.api_json["content"]):
            if row.kind is ChatItemKind.TOOL_RESULT and block.get("type") != "tool_result":
                continue  # the round countdown after a round's results is the loop's, not a tool's
            text = block.get("text") if block.get("type") == "text" else block.get("content")
            if isinstance(text, str):
                parts.append(text)
    return parts


def next_ids(rows: Sequence[ConversationItemRow]) -> Ids:
    """Where a chat's figure and excerpt ids go on from: one past the highest printed. Not a
    count: a tool that failed after printing some figures used ids no result holds, and a count
    would hand the ids after that gap out a second time."""
    figure = excerpt = 0
    for row in rows:
        if row.kind is ChatItemKind.TOOL_RESULT:
            for f in row.payload_json.get("figures", []):
                figure = max(figure, int(str(f["id"])[1:]))
            for e in row.payload_json.get("excerpts", []):
                excerpt = max(excerpt, int(str(e["id"])[1:]))
    return Ids(figure=figure + 1, excerpt=excerpt + 1)


# --- taking a message ----------------------------------------------------------------------------

_LIVE: set[tuple[Path, str]] = set()
_LIVE_LOCK = threading.Lock()


def _key(chat: Chat, conversation_id: str) -> tuple[Path, str]:
    return chat.user_db.path.resolve(), conversation_id


def choose(chat: Chat, model: str | None, effort: ChatEffort | None) -> tuple[str, ChatEffort]:
    """The model and effort a message asks for, checked against what the config offers."""
    offered = [m.id for m in chat.cfg.models]
    if model is not None and model not in offered:
        raise ChatError(f"model: {model} is not one the chat offers", "model")
    if effort is not None and effort not in chat.cfg.efforts:
        raise ChatError(f"effort: {effort.value} is not one the chat offers", "effort")
    return model or chat.cfg.default_model, effort or chat.cfg.default_effort


def _checked(chat: Chat, text: str) -> str:
    text = text.strip()
    if not text:
        raise ChatError("text: a message needs words", "text")
    if len(text) > chat.cfg.max_message_chars:
        raise ChatError(f"text: at most {chat.cfg.max_message_chars} characters", "text")
    return text


def start(
    chat: Chat, text: str, model: str | None = None, effort: ChatEffort | None = None
) -> tuple[ConversationRow, str]:
    """A new chat with its first message. Returns it (working) and the reply's turn id; the
    caller then runs `reply`. Its title is the message, cut to length (C8)."""
    text = _checked(chat, text)
    picked, level = choose(chat, model, effort)
    with closing(chat.user_db.connect()) as con:
        chats = chat.conversations(con)
        row = chats.create(title_from(text), picked, level)
        return _ask(chat, chats, row.id, text, model=picked, effort=level)


def send(
    chat: Chat,
    conversation_id: str,
    text: str,
    model: str | None = None,
    effort: ChatEffort | None = None,
) -> tuple[ConversationRow, str]:
    """A message to a chat. `NotFoundError` for a chat that isn't this owner's;
    `ConversationBusyError` while a reply is running. No model or effort keeps the chat's."""
    text = _checked(chat, text)
    with closing(chat.user_db.connect()) as con:
        chats = chat.conversations(con)
        row = chats.get(conversation_id)
        picked, level = choose(chat, model or row.model, effort or row.effort)
        return _ask(chat, chats, conversation_id, text, model=picked, effort=level)


def _ask(
    chat: Chat,
    chats: Conversations,
    conversation_id: str,
    text: str,
    *,
    model: str,
    effort: ChatEffort,
) -> tuple[ConversationRow, str]:
    key = _key(chat, conversation_id)
    with _LIVE_LOCK:
        if key in _LIVE:
            raise ConversationBusyError("Nebula is still answering this chat's last message")
        _LIVE.add(key)  # claimed here, released by `reply` (or below, if the message isn't taken)
    began = False
    try:
        try:
            row = chats.begin_reply(conversation_id, model, effort)
        except ConversationBusyError:
            # Marked working by a reply no longer running in this process (it stopped
            # mid-reply): end that reply with a plain view, so the chat can go on.
            _end_interrupted(chats, conversation_id)
            row = chats.begin_reply(conversation_id, model, effort)
        began = True
        turn_id = chat.make_id()
        earlier = [r for r in chats.items(conversation_id) if r.api_json is not None]
        after_results = bool(earlier) and earlier[-1].kind is ChatItemKind.TOOL_RESULT
        chats.append(
            conversation_id,
            turn_id,
            ChatUserMessage(text=text),
            api=user_message(context_block(chat), text, after_results=after_results),
        )
    except BaseException:
        if began:
            chats.end_reply(conversation_id)  # the message was not taken: the chat is not working
        with _LIVE_LOCK:
            _LIVE.discard(key)
        raise
    return row, turn_id


def _end_interrupted(chats: Conversations, conversation_id: str) -> None:
    """End a reply that stopped mid-way: a plain view on its own turn, and the chat idle."""
    stored = chats.items(conversation_id)
    if stored and stored[-1].kind not in (ChatItemKind.ANSWER, ChatItemKind.PLAIN):
        chats.append(
            conversation_id,
            stored[-1].turn_id,
            ChatPlain(reason=ChatPlainReason.MODEL_ERROR, message=INTERRUPTED, grounding=None),
        )
    chats.end_reply(conversation_id)


def recover_interrupted(user_db: UserDatabase) -> int:
    """End every reply this process is not running: chats left `working` by a process that
    stopped mid-reply (an API restart). The page can't send to a working chat, so without this
    such a chat would stay stuck. Called once when a process first serves the chats; returns how
    many it ended. Which replies are alive is known per process: a reply another process is
    still writing (`glint nebula ask` in a terminal) would be ended here and go on to store its
    answer after the plain view."""
    owner_id = user_db.ensure().id
    ended = 0
    with closing(user_db.connect()) as con:
        chats = Conversations(con, owner_id)
        for row in chats.all():
            with _LIVE_LOCK:
                live = (user_db.path.resolve(), row.id) in _LIVE
            if row.status is ChatStatus.WORKING and not live:
                _end_interrupted(chats, row.id)
                ended += 1
    return ended


def abandon(chat: Chat, conversation_id: str, turn_id: str) -> None:
    """A message was taken but its reply can't be run (the job runner refused it): end the
    reply with a plain view, so the chat isn't left working."""
    try:
        with closing(chat.user_db.connect()) as con:
            chats = chat.conversations(con)
            chats.append(
                conversation_id,
                turn_id,
                ChatPlain(
                    reason=ChatPlainReason.MODEL_ERROR,
                    message=PLAIN_MESSAGES[ChatPlainReason.MODEL_ERROR],
                    grounding=None,
                ),
                build_id=chat.build.build_id,
            )
            chats.end_reply(conversation_id)
    finally:
        with _LIVE_LOCK:
            _LIVE.discard(_key(chat, conversation_id))


# --- the reply -----------------------------------------------------------------------------------


@dataclass
class _Reply:
    chat: Chat
    chats: Conversations
    conversation: ConversationRow
    turn_id: str
    cost: float = 0.0
    before: list[Message] = field(default_factory=list[Message])
    """A rejected answer and its correction, not yet stored: they ride on the next item that is
    (the retry's first tool call, or its answer), so the history replays them where they were."""
    asked: set[tuple[str, str]] = field(default_factory=set[tuple[str, str]])  # this reply's calls

    def plain(
        self,
        reason: ChatPlainReason,
        result: GroundingResult | None = None,
        detail: str | None = None,
    ) -> None:
        if detail:
            log.info("nebula_plain %s: %s", reason.value, detail)
        self.chats.append(
            self.conversation.id,
            self.turn_id,
            ChatPlain(reason=reason, message=PLAIN_MESSAGES[reason], grounding=result),
            **self.totals(),
        )

    def totals(self) -> dict[str, Any]:
        return {
            "build_id": self.chat.build.build_id,
            "model": self.conversation.model,
            "effort": self.conversation.effort,
            "cost_usd": self.cost,
        }


def reply(chat: Chat, conversation_id: str, turn_id: str) -> None:
    """Answer the chat's last message: store each step as it happens, then the grounded answer
    or a plain view. Never raises for anything a model or a tool did; the chat is idle again
    when it returns, whatever happened."""
    try:
        with closing(chat.user_db.connect()) as con:
            chats = chat.conversations(con)
            try:
                conversation = chats.get(conversation_id)
            except NotFoundError:
                chats.end_reply(conversation_id)  # deleted since the message: nothing to answer
                return
            run = _Reply(chat, chats, conversation, turn_id)
            try:
                _run(run)
            except Exception:
                log.exception("nebula_reply_failed")
                run.plain(ChatPlainReason.MODEL_ERROR)
            finally:
                chats.end_reply(conversation_id)
    finally:
        with _LIVE_LOCK:
            _LIVE.discard(_key(chat, conversation_id))


def _history_tokens(run: _Reply) -> int:
    """The size of the chat's last request, in tokens, as the API counted it: what the next one
    resends, plus what the model wrote."""
    row = run.chats.con.execute(
        "SELECT input_tokens + cache_read_tokens + cache_write_tokens + output_tokens"
        " FROM llm_calls WHERE owner_id = ? AND ref_kind = 'conversation' AND ref_id = ?"
        " ORDER BY created_at DESC, rowid DESC LIMIT 1",
        (run.chats.owner_id, run.conversation.id),
    ).fetchone()
    return int(row[0]) if row is not None else 0


def _under_another_brief(run: _Reply) -> bool:
    """An earlier round of this chat was asked under another version of the brief, the tools or
    the answer's schema (`chat_prompt`)."""
    rows = run.chats.con.execute(
        "SELECT DISTINCT prompt_version FROM llm_calls"
        " WHERE owner_id = ? AND ref_kind = 'conversation' AND ref_id = ?",
        (run.chats.owner_id, run.conversation.id),
    ).fetchall()
    return any(str(r[0]) != run.chat.prompt.version for r in rows)


def _run(run: _Reply) -> None:
    chat, conversation = run.chat, run.conversation
    rows = run.chats.items(conversation.id)
    if _history_tokens(run) > chat.cfg.max_history_tokens:
        run.plain(ChatPlainReason.TOO_LONG)
        return
    messages = history(rows)
    sources = source_text(rows)
    ctx = ToolContext(
        build=chat.build,
        user_db_path=chat.user_db.path,
        owner_id=chat.owner_id,
        paths=chat.paths,
        ids=next_ids(rows),
    )
    if chat.filing_reader is not None:
        ctx.filing_reader = chat.filing_reader
    known = _printed(rows)
    views = [r.payload_json for r in rows if r.kind is ChatItemKind.TOOL_RESULT]
    if _under_another_brief(run):
        # Its thinking was produced under another system prompt or tool set: sent as it is the
        # API may refuse the history. Leaving out all of the thinking is always allowed.
        messages = without_thinking(messages)
    retried = False
    first_reasons: list[str] = []
    for round_no in range(chat.cfg.max_tool_rounds):
        got = chat.gateway.converse(
            prompt=chat.prompt,
            messages=messages,
            tools=toolbox.specs(),
            schema=NebulaAnswer,
            model=conversation.model,
            effort=conversation.effort,
            run_id=run.turn_id,
            ref_id=conversation.id,
        )
        run.cost += got.cost_usd
        if got.plain_reason is not None:
            run.plain(_plain_reason(chat, got, first=round_no == 0), detail="; ".join(got.messages))
            return
        if got.wants_tools:
            if round_no == chat.cfg.max_tool_rounds - 1:
                break  # no round is left to read what these calls would print
            left = chat.cfg.max_tool_rounds - round_no - 1
            results = _tool_round(
                run, ctx, got, left=left, sources=sources, known=known, views=views
            )
            messages.append(got.assistant_message())
            messages.append({"role": "user", "content": results})
            continue
        answer, reasons = _check(chat, ctx, got.text, sources, known)
        if answer is not None and not reasons:
            api: Message = got.assistant_message()
            if run.before:
                api["before"], run.before = run.before, []
            result = GroundingResult(
                passed=True,
                attempts=2 if retried else 1,
                reasons=first_reasons,
                fallback=False,
            )
            run.chats.append(
                conversation.id,
                run.turn_id,
                _answer(ctx, answer, views, result, known),
                api=api,
                llm_call_id=got.call_id,
                **run.totals(),
            )
            return
        if retried or round_no == chat.cfg.max_tool_rounds - 1:
            attempts = 2 if retried else 1
            run.plain(
                ChatPlainReason.GROUNDING_FAILED,
                GroundingResult(
                    passed=False,
                    attempts=attempts,
                    reasons=[*first_reasons, *reasons],
                    fallback=True,
                ),
            )
            return
        retried, first_reasons = True, reasons
        run.before = [got.assistant_message(), _correction(reasons)]
        messages.extend(run.before)
    run.plain(ChatPlainReason.TOOL_ROUNDS)


def _plain_reason(chat: Chat, got: Round, *, first: bool) -> ChatPlainReason:
    """The chat's reason for a round the gateway stopped. On a reply's first round, a run cap or
    a price tier that refuses the request means the history alone is too big to send: that is
    "start a new chat", not a reply that overspent (docs/decisions/WT-70.md, known limits)."""
    reason = got.plain_reason or PlainReason.MODEL_ERROR
    if first and reason is PlainReason.RUN_BUDGET:
        return ChatPlainReason.TOO_LONG
    if first and reason is PlainReason.UNPRICED and got.model in chat.gateway.cfg.prices:
        return ChatPlainReason.TOO_LONG
    return _GATEWAY_REASONS.get(reason, ChatPlainReason.MODEL_ERROR)


def _printed(rows: Sequence[ConversationItemRow]) -> set[str]:
    ids: set[str] = set()
    for row in rows:
        if row.kind is ChatItemKind.TOOL_RESULT:
            ids.update(str(f["id"]) for f in row.payload_json.get("figures", []))
            ids.update(str(e["id"]) for e in row.payload_json.get("excerpts", []))
    return ids


def _tool_round(
    run: _Reply,
    ctx: ToolContext,
    got: Round,
    *,
    left: int,
    sources: list[str],
    known: set[str],
    views: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Store a round's calls, run each in the order asked, store each result; returns the
    blocks that answer them together: each call's `tool_result`, then how many rounds the reply
    has left (`rounds_left`), which is kept with the last result so the history replays it."""
    uses = got.tool_uses
    shares = _shares(got.blocks)
    refused: dict[str, str] = {}
    for use, share in zip(uses, shares, strict=True):
        raw = cast(dict[str, Any], use.get("input") or {})
        call_id, name = str(use["id"]), str(use["name"])
        phrase = _verdict_in(run.chat, raw)
        if phrase is not None:
            refused[call_id] = phrase
        api: Message = {"role": "assistant", "content": share}
        if run.before:
            api["before"], run.before = run.before, []
        run.chats.append(
            run.conversation.id,
            run.turn_id,
            # A step row shows the call's input and label before any check, so a call whose
            # input holds a verdict word is stored without them (C1, C2).
            ChatToolCall(call_id=call_id, tool=name, label=REFUSED_LABEL, input={})
            if phrase is not None
            else ChatToolCall(
                call_id=call_id, tool=name, label=toolbox.label(name, raw), input=raw
            ),
            api=api,
            llm_call_id=got.call_id,
        )
    blocks: list[dict[str, Any]] = []
    for use in uses:
        name, call_id = str(use["name"]), str(use["id"])
        raw = cast(dict[str, Any], use.get("input") or {})
        asked = (name, json.dumps(raw, sort_keys=True))
        if call_id in refused:
            out: ToolOutput = ToolOutput(
                text=VERDICT_INPUT.format(phrase=refused[call_id]), summary="", error=REFUSED_ERROR
            )
        elif asked in run.asked:
            out = toolbox.failed(ALREADY_READ.format(tool=name))
        else:
            out = toolbox.run_tool(ctx, name, raw)
            if out.ok:
                run.asked.add(asked)  # a call that failed may be asked again, and fail again
        block: dict[str, Any] = {"type": "tool_result", "tool_use_id": call_id, "content": out.text}
        if not out.ok:
            block["is_error"] = True
        payload = ChatToolResult(
            call_id=call_id,
            tool=name,
            ok=out.ok,
            summary=out.summary,
            figures=out.figures,
            excerpts=out.excerpts,
            view=out.view,
            error=out.error,
        )
        share = [block]
        if use is uses[-1]:
            share.append({"type": "text", "text": rounds_left(left)})
        run.chats.append(
            run.conversation.id,
            run.turn_id,
            payload,
            api={"role": "user", "content": share},
        )
        blocks.extend(share)
        sources.append(out.text)
        known.update(f.id for f in out.figures)
        known.update(e.id for e in out.excerpts)
        views.append(payload.model_dump(mode="json"))
    return blocks


_COUNT = ("no", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten")


def _verdict_in(chat: Chat, raw: dict[str, Any]) -> str | None:
    """The first of the research surface's verdict phrases found in a tool call's input (a
    screen's name, a lookup's words), or None. Matched as `grounding.check` matches prose: whole
    words, any case, a space also matching a hyphen."""
    text = json.dumps(raw, ensure_ascii=False)
    for phrase in chat.gateway.cfg.verdict_phrases:
        words = r"[\s\-]+".join(re.escape(w) for w in phrase.split())
        if re.search(rf"(?<![A-Za-z]){words}(?![A-Za-z])", text, re.IGNORECASE):
            return phrase
    return None


def rounds_left(left: int) -> str:
    """What follows a round's tool results: how many more times the reply may ask the model.

    A reply has `chat.max_tool_rounds` rounds and no way to take a tool away for the last one
    (the tools must be the same on every round, docs/decisions/WT-70.md), so the model is told
    where it stands after every step, in words (a digit here would be a figure it could quote)."""
    count = _COUNT[left] if left < len(_COUNT) else "several"
    if left <= 1:
        return (
            "Rounds left in this reply: one. Your next message must be the answer's JSON. "
            "A tool call now would end the reply with no answer."
        )
    if left <= 3:
        return (
            f"Rounds left in this reply: {count}. Answer now unless one more call is essential "
            "to the question."
        )
    return f"Rounds left in this reply: {count}. Answer as soon as the question is covered."


def _shares(blocks: Sequence[dict[str, Any]]) -> list[list[dict[str, Any]]]:
    """A round's blocks split among its tool calls, in order: each call's item keeps the blocks
    up to and including its own `tool_use` (thinking and text before it), and the last one any
    that follow. Joined back in order they are the round as the API returned it."""
    shares: list[list[dict[str, Any]]] = []
    pending: list[dict[str, Any]] = []
    for block in blocks:
        pending.append(block)
        if block.get("type") == "tool_use":
            shares.append(pending)
            pending = []
    if pending and shares:
        shares[-1].extend(pending)
    return shares


def _correction(reasons: list[str]) -> Message:
    listed = "\n".join(f"- {r}" for r in reasons)
    return {
        "role": "user",
        "content": [
            {
                "type": "text",
                "text": "Your answer was checked and not shown, for these reasons:\n"
                f"{listed}\n"
                "Write the answer again in the same JSON format. Use only figures the tools "
                "printed, written exactly as printed, and cite them by id. If a figure you "
                "wanted was never printed, say the point in words or call the tool that "
                "prints it. This is the last attempt.",
            }
        ],
    }


def _check(
    chat: Chat, ctx: ToolContext, text: str, sources: list[str], known: set[str]
) -> tuple[NebulaAnswer | None, list[str]]:
    """(the answer, why it can't be shown). Glint's grounding rules for the research surface,
    then the chat's own: the JSON asked for, with words in it, citing only ids a tool printed."""
    try:
        answer = NebulaAnswer.model_validate(json.loads(text))
    except (json.JSONDecodeError, ValidationError) as exc:
        return None, [f"the answer was not the JSON format asked for ({type(exc).__name__})"]
    rules = grounding.GroundingRules(
        surface=LlmSurface.RESEARCH,
        verdict_phrases=chat.gateway.cfg.verdict_phrases,
        resolve_ticker=lambda t: ctx.company(t) is not None,
    )
    # The notes are the model's own working and are never stored where a page reads them, so
    # they are not what the check is for: only what the person would see is checked.
    shown = answer.model_copy(update={"notes": ""})
    reasons = grounding.check(shown, "\n".join(sources), rules)
    if not answer.text.strip():
        reasons.append("the answer has no text")
    unknown = [c for c in answer.cites if c not in known]
    if unknown:
        reasons.append(
            f"cites ids no tool printed in this chat: {', '.join(dict.fromkeys(unknown))}"
        )
    return answer, reasons


# --- the answer as the page shows it -------------------------------------------------------------


def _latest(views: Sequence[dict[str, Any]], tool: str, key: str) -> dict[str, Any] | None:
    for payload in reversed(views):
        view = payload.get("view")
        if payload.get("tool") == tool and payload.get("ok") and view and view.get(key):
            return cast(dict[str, Any], view)
    return None


def _action(ctx: ToolContext, ask: ActionAsk, views: Sequence[dict[str, Any]]) -> ChatAction | None:
    """One card: its link built here, never by the model. None when the step has nothing to
    open (no such company, no ticker where one is needed)."""
    ticker: str | None = None
    if ask.ticker:
        found = ctx.company(ask.ticker)
        if found is None:
            return None
        ticker = found[1]
    kind = ask.kind
    if kind == "open_screener":
        ran = _latest(views, "run_screen", "href")
        if ran is None:
            return ChatAction(
                kind=kind, label="Open the screener", href="/screener", ticker=None, costs=False
            )
        return ChatAction(
            kind=kind,
            label=f"Open “{ran['name']}” in the screener",
            href=str(ran["href"]),
            ticker=None,
            costs=False,
        )
    if kind == "open_room":
        return ChatAction(
            kind=kind,
            label=f"Take {ticker} to the agent room" if ticker else "Open the agent room",
            href=f"/fund/room?ticker={ticker}" if ticker else "/fund/room",
            ticker=ticker,
            costs=True,
        )
    if ticker is None:
        return None
    if kind == "open_pitch":
        stored = _latest(views, "stored_pitch", "pitch_id")
        mine = stored is not None and stored.get("ticker") == ticker
        return ChatAction(
            kind=kind,
            label=f"Open the pitch on {ticker}" if mine else "Open the pitches",
            href=str(stored["href"]) if stored is not None and mine else "/pitches",
            ticker=ticker,
            costs=False,
        )
    labels = {
        "open_research": (f"Open {ticker}’s research page", f"/research/{ticker}", False),
        "generate_report": (f"Generate a research report on {ticker}", f"/research/{ticker}", True),
        "open_filing": (f"Open {ticker}’s annual report", f"/research/{ticker}/filing", False),
    }
    label, href, costs = labels[kind]
    return ChatAction(kind=kind, label=label, href=href, ticker=ticker, costs=costs)


_INLINE_IDS = re.compile(r"\s*[\[(]((?:[fe]\d+)(?:\s*,\s*[fe]\d+)*)[\])]")


def _without_ids(text: str, known: set[str]) -> tuple[str, list[str]]:
    """The prose without the bracketed ids a model sometimes leaves in it ("… [e26]"), and
    the ids it named that way. The page links a cited figure where its text appears and lists
    cited excerpts under the answer, so an id in the prose is noise; the id itself is kept as a
    citation. Only ids a tool printed are removed: anything else in brackets is the model's."""
    found: list[str] = []

    def drop(m: re.Match[str]) -> str:
        ids = [i.strip() for i in m.group(1).split(",")]
        if not all(i in known for i in ids):
            return m.group(0)
        found.extend(ids)
        return ""

    return _INLINE_IDS.sub(drop, text).strip(), found


def _answer(
    ctx: ToolContext,
    answer: NebulaAnswer,
    views: Sequence[dict[str, Any]],
    result: GroundingResult,
    known: set[str],
) -> ChatAnswer:
    actions: list[ChatAction] = []
    for ask in answer.actions:
        card = _action(ctx, ask, views)
        if card is not None and (card.kind, card.href) not in {(a.kind, a.href) for a in actions}:
            actions.append(card)
    text, inline = _without_ids(answer.text, known)
    return ChatAnswer(
        text=text,
        cites=list(dict.fromkeys([*answer.cites, *inline])),
        choices=[c.strip() for c in answer.choices if c.strip()],
        unknowns=[u.strip() for u in answer.unknowns if u.strip()],
        questions=[q.strip() for q in answer.questions if q.strip()],
        actions=actions[:MAX_ACTIONS],
        grounding=result,
    )
