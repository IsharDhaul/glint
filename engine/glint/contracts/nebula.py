"""Nebula's chat: the bodies of `/api/nebula/*` (docs/nebula/CHAT.md; WT-71 builds, WT-72 shows).

A chat is a list of items in order: what the person asked, each tool call and what the tool
printed, then the answer or the plain view that ends the reply. The answer is stored and sent only
after grounding (principle 10, PLAN.md D21): every figure in it is one a tool printed. Nothing
here streams a token.
"""

from datetime import date, datetime
from typing import Any, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from glint.contracts.api import ApiResponse, CellNote, CellValue
from glint.contracts.enums import (
    Basis,
    ChatEffort,
    ChatFigureSource,
    ChatItemKind,
    ChatPlainReason,
    ChatStatus,
)
from glint.contracts.llm import GroundingResult


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


# --- what the composer offers ---------------------------------------------------------------------


class ChatModelOption(_Model):
    id: str = Field(description="The model id sent to the API, e.g. claude-sonnet-5-5")
    label: str = Field(description="Anthropic's own name for it, e.g. Sonnet 5.5")


class NebulaOptionsResponse(ApiResponse):
    """`GET /api/nebula/options`: the composer's two pickers, from `chat` in config/llm.yaml."""

    models: list[ChatModelOption]
    efforts: list[ChatEffort] = Field(description="The effort levels offered, lowest first")
    default_model: str
    default_effort: ChatEffort
    max_message_chars: int = Field(description="The longest message the composer may send")
    model_available: bool = Field(description="False without ANTHROPIC_API_KEY")


# --- what a tool printed --------------------------------------------------------------------------


class ChatFigure(_Model):
    """One figure a tool printed, with where it came from. The answer may write a figure only as
    `text` shows it."""

    id: str = Field(description="Unique within the chat; the answer cites figures by id")
    label: str = Field(description="What the figure is, e.g. ROIC (TTM)")
    text: str = Field(description="The figure as printed, e.g. 38.1%; em dash or n/m when null")
    value: CellValue
    unit: str | None
    source: ChatFigureSource
    ticker: str | None
    metric_id: str | None = Field(description="Set for a metric's value")
    line_item: str | None = Field(description="Set for a line of the financials")
    basis: Basis | None
    period_end: date | None
    tag: str | None = Field(description="The XBRL tag, when the value came from one")
    accession: str | None = Field(description="The filing it came from, when it came from one")
    note: CellNote | None = Field(description="A null reason, or a note on a real value")
    choice: bool = Field(
        description="True: it rests on an assumption somebody chose (a DCF output, a screen "
        "Nebula wrote). Shown labelled as a choice, never as a fact (principle 10)"
    )


class ChatExcerpt(_Model):
    """Words quoted from a filing, verbatim, with their offsets."""

    id: str = Field(description="Unique within the chat; the answer cites excerpts by id")
    ticker: str
    accession: str
    document: str
    section: str | None
    start: int
    end: int
    text: str


# --- the items of a chat --------------------------------------------------------------------------


class ChatUserMessage(_Model):
    text: str


class ChatToolCall(_Model):
    """Nebula asked one of Glint's read-only tools."""

    call_id: str = Field(description="Pairs this call with its result")
    tool: str = Field(description="The tool's name, e.g. explain_metric")
    label: str = Field(description="The step in words, e.g. Reading ADBE's metrics")
    input: dict[str, Any]


class ChatToolResult(_Model):
    """What the tool printed. `view` is the tool's own payload for the page (a screen's funnel, a
    comps table); its shape belongs to the tool."""

    call_id: str
    tool: str
    ok: bool
    summary: str = Field(description="One line for the step row, e.g. 14 figures")
    figures: list[ChatFigure]
    excerpts: list[ChatExcerpt]
    view: dict[str, Any] | None
    error: str | None = Field(description="Why the tool had nothing, in words; null when ok")


class ChatAction(_Model):
    """A next step the person may take. Opening a page costs nothing; an action that would call a
    model says what it costs, and happens on the page it opens, never from the chat."""

    kind: Literal[
        "open_research",
        "open_filing",
        "open_screener",
        "open_pitch",
        "open_room",
        "generate_report",
    ]
    label: str
    href: str = Field(description="A path in the app; built by code, never by the model")
    ticker: str | None
    costs: bool = Field(description="True: the page it opens can go on to call a model")


class ChatAnswer(_Model):
    """Nebula's answer, after grounding. Research, not a decision: it describes and asks
    (principle 5)."""

    text: str = Field(description="The prose. Every figure in it is one a tool printed")
    cites: list[str] = Field(description="Ids of the figures and excerpts the prose rests on")
    choices: list[str] = Field(
        description="Assumptions and filters Nebula chose, each in a sentence. Shown as choices"
    )
    unknowns: list[str] = Field(description="What it doesn't know")
    questions: list[str] = Field(description="Questions this raises")
    actions: list[ChatAction]
    grounding: GroundingResult


class ChatPlain(_Model):
    """A reply with no answer, and why. The tool results before it stay in the chat."""

    reason: ChatPlainReason
    message: str = Field(description="The reason in a sentence, and what to do")
    grounding: GroundingResult | None = Field(description="Set when the figure check failed")


class ConversationItem(_Model):
    """One step of a chat. Exactly one of the payloads is set: the one `kind` names."""

    id: str
    seq: int = Field(ge=1)
    turn_id: str = Field(description="One reply: a question and everything up to its end")
    kind: ChatItemKind
    created_at: datetime
    user: ChatUserMessage | None = None
    tool_call: ChatToolCall | None = None
    tool_result: ChatToolResult | None = None
    answer: ChatAnswer | None = None
    plain: ChatPlain | None = None
    # The reply's own totals, on the item that ends it (an answer or a plain view).
    model: str | None = None
    effort: ChatEffort | None = None
    cost_usd: float | None = None
    build_id: str | None = None

    @model_validator(mode="after")
    def _one_payload(self) -> Self:
        set_ = {k.value for k in ChatItemKind if getattr(self, k.value) is not None}
        if set_ != {self.kind.value}:
            raise ValueError(f"a {self.kind.value} item carries exactly its own payload")
        return self


# --- chats ----------------------------------------------------------------------------------------


class ConversationSummary(_Model):
    id: str
    title: str
    model: str = Field(description="The model the next reply uses: the last one picked")
    effort: ChatEffort
    status: ChatStatus
    created_at: datetime
    updated_at: datetime


class ConversationListResponse(ApiResponse):
    """`GET /api/nebula/conversations`: newest first; deleted chats are not listed."""

    conversations: list[ConversationSummary]


class ConversationResponse(ApiResponse):
    conversation: ConversationSummary
    items: list[ConversationItem]


class ChatMessageIn(_Model):
    """A message to Nebula: `POST /api/nebula/conversations` starts a chat with it, and
    `POST …/{id}/messages` adds it to one. Sending is the only thing here that can spend."""

    text: str = Field(min_length=1)
    model: str | None = Field(default=None, description="null: the chat's, or the default")
    effort: ChatEffort | None = None


class ConversationRename(_Model):
    """`PATCH /api/nebula/conversations/{id}`."""

    title: str = Field(min_length=1, max_length=120)


class ChatEvent(_Model):
    """One server-sent event per stored item, and one each time the chat's status changes. An
    answer is sent only after grounding (D21)."""

    kind: Literal["item", "status"]
    conversation_id: str
    item: ConversationItem | None = None
    status: ChatStatus | None = None
