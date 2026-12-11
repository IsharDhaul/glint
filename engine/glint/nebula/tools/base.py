"""What every one of Nebula's tools is made of (docs/nebula/CHAT.md §4).

A tool is a pydantic input, a function and a label. The function takes a `ToolContext` (the
build, the user database, where the raw files are) and the input, and returns a `ToolOutput`:

- `text`: what the model reads. Every figure in it is formatted with `glint.llm.format`, exactly
  as the page shows it, and carries an id in square brackets (`[f12]`), so the answer can write
  the figure as printed and cite it. Raw fractions never appear: "0.152" would not license
  "15.2%", and grounding would fail an honest answer.
- `figures` and `excerpts`: the same values with where they came from (metric, line item, period,
  XBRL tag, accession), in the contract's shapes. The page links each cited figure to these.
- `view`: the tool's own payload for the page (a screen's funnel, a comps table).

A tool never raises for something the model could have got wrong (an unknown ticker, an invalid
screen): that is a result with `error` set, which the model reads and answers from. A tool reads
and never writes: the build is opened read-only, and the user database through `read_only`.
"""

import sqlite3
from collections.abc import Callable, Generator
from contextlib import closing, contextmanager
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict

from glint.api.build import Build
from glint.api.search import Entry, SearchIndex
from glint.contracts.api import CellNote, CellValue
from glint.contracts.enums import (
    NOTE_DISPLAY,
    Basis,
    ChatFigureSource,
    NoteCode,
    NoteDisplay,
    Unit,
)
from glint.contracts.nebula import ChatExcerpt, ChatFigure
from glint.core.paths import Paths
from glint.filingtext.models import FilingText
from glint.filingtext.service import cached_filing_text
from glint.llm import format as fmt
from glint.llm.chat import ToolSpec
from glint.scorecard.read import read_only

# A null reason in words, as the page says it (`NOTE_DISPLAY` in web/src/lib/notes.ts; a test
# compares the two). The cell's own message from the build follows it where there is one.
REASON_WORDS: dict[NoteCode, str] = {
    NoteCode.MISSING_INPUT: "A required input isn't in the filings",
    NoteCode.NEGATIVE_DENOMINATOR: "Not meaningful: the denominator is zero or negative",
    NoteCode.NOT_APPLICABLE_SECTOR: "Not meaningful for this sector",
    NoteCode.FOREIGN_PRICE_BASIS: (
        "Not meaningful: foreign filer's share basis or currency doesn't match the US price"
    ),
    NoteCode.INSUFFICIENT_HISTORY: "Not enough history yet",
    NoteCode.STALE_DATA: "Inputs are older than the freshness limit",
    NoteCode.NO_INTEREST_EXPENSE: "Not meaningful: no interest expense reported",
    NoteCode.SMALL_PEER_GROUP: "Too few companies in the sector for a sector comparison",
    NoteCode.DERIVED_INPUT: "Uses a derived input",
    NoteCode.ASSUMED_TAX_RATE: "Uses the statutory tax rate",
    NoteCode.INPUT_EXCLUDES: "An input leaves out an item the filing doesn't place",
    NoteCode.EXTREME_VALUE: "Outside the usual range: check the inputs",
    NoteCode.NOT_CLASSIFIED: "The call's questions haven't been classified yet",
    NoteCode.NO_QUESTIONS: "Not meaningful: the call has no analyst questions",
    NoteCode.PARTIAL_LABELS: "Only some of the call's questions have a label",
}

BASIS_WORDS: dict[Basis, str] = {
    Basis.TTM: "trailing twelve months",
    Basis.MRQ: "most recent quarter",
    Basis.FY: "fiscal year",
    Basis.Q: "latest quarter",
    Basis.DAILY: "daily prices",
    Basis.MIXED: "mixed bases",
    Basis.BUILD: "computed at build time",
}

SYNTHETIC_NOTICE = (
    "Synthetic build: every company, figure and filing here is fictional and illustrative. "
    "Say so, and never connect one to a real company."
)


FilingReader = Callable[[str, Paths], tuple[FilingText | None, bool, str | None]]
"""(ticker, paths) -> (the annual report's extraction, whether its documents are on disk, what
is missing): `filingtext.service.cached_filing_text`, which never calls the network. A frozen
world passes its own, reading the extraction it froze."""


class ToolInput(BaseModel):
    """A tool's input. Strict: no extra keys, every field required (`ToolSpec` sends the schema
    with `strict: true`, and the API's limits count each optional or union-typed field)."""

    model_config = ConfigDict(extra="forbid")


@dataclass
class Ids:
    """The next figure and excerpt ids of a chat. Ids are unique within the chat, so a later
    reply can cite a figure an earlier one printed; they count up in the order tools ran."""

    figure: int = 1
    excerpt: int = 1

    def next_figure(self) -> str:
        out = f"f{self.figure}"
        self.figure += 1
        return out

    def next_excerpt(self) -> str:
        out = f"e{self.excerpt}"
        self.excerpt += 1
        return out


@dataclass
class ToolContext:
    """What a tool may read. `owner_id` scopes every read of the user database."""

    build: Build
    user_db_path: Path
    owner_id: str
    paths: Paths
    ids: Ids = field(default_factory=Ids)
    filing_reader: FilingReader = cached_filing_text

    @property
    def index(self) -> SearchIndex:
        return self.build.cached("search", lambda b: SearchIndex.from_connection(b.cursor()))

    def company(self, ticker: str) -> tuple[Entry, str] | None:
        """The company listing `ticker` and the ticker as the build stores it, or None."""
        return self.index.lookup(ticker.strip())

    @contextmanager
    def user(self) -> Generator[sqlite3.Connection]:
        """The user database on a connection that can't write (read-only mode, `query_only`).
        A tool never migrates or creates it: the chat that called the tool already has."""
        with closing(read_only(self.user_db_path)) as con:
            yield con


@dataclass
class ToolOutput:
    text: str
    summary: str
    figures: list[ChatFigure] = field(default_factory=list[ChatFigure])
    excerpts: list[ChatExcerpt] = field(default_factory=list[ChatExcerpt])
    view: dict[str, Any] | None = None
    error: str | None = None

    @property
    def ok(self) -> bool:
        return self.error is None


def failed(message: str) -> ToolOutput:
    """A tool that had nothing: the reason is what the model reads and what the step row says."""
    return ToolOutput(text=message, summary="", error=message)


def unknown_ticker(ticker: str) -> ToolOutput:
    return failed(
        f"No company with ticker {ticker!r} in this build. Look it up with find_company; a "
        "company that isn't found may be outside the build's universe."
    )


@dataclass(frozen=True)
class Tool:
    """One tool: `spec()` is what the model is told, `run` what code does, `label` the step in
    words while it runs (the page words the tools it knows itself and falls back to this)."""

    name: str
    description: str
    input: type[ToolInput]
    run: Callable[[ToolContext, Any], ToolOutput]
    label: Callable[[Any], str]

    def spec(self) -> ToolSpec:
        return ToolSpec(self.name, self.description, self.input)


# --- printing figures ----------------------------------------------------------------------------


def possessive(who: str) -> str:
    return f"{who}’" if who.lower().endswith("s") else f"{who}’s"


def null_text(note: CellNote | None) -> str:
    """ "—" for a missing value, "n/m" for one that isn't meaningful (principle 3)."""
    if note is not None and NOTE_DISPLAY.get(note.code) is NoteDisplay.NOT_MEANINGFUL:
        return NoteDisplay.NOT_MEANINGFUL.value
    return NoteDisplay.MISSING.value


def reason(note: CellNote | None) -> str:
    """A note in words: the code's sentence, then the cell's own message when it adds to it."""
    if note is None:
        return "no reason recorded"
    words = REASON_WORDS.get(note.code, note.code.value)
    message = note.message.strip()
    if not message or message.rstrip(".").lower() == words.rstrip(".").lower():
        return words
    return f"{words}. {message}"


def period_words(basis: Basis | None, period_end: date | None) -> str:
    parts: list[str] = []
    if basis is not None:
        parts.append(BASIS_WORDS[basis])
    if period_end is not None:
        parts.append(f"period ending {period_end.isoformat()}")
    return ", ".join(parts)


class Printer:
    """Builds a tool's text and its figures together, so a figure is printed once, the same way,
    in both. `figure()` returns the line the model reads; `lines` collects the text."""

    def __init__(self, ids: Ids) -> None:
        self.ids = ids
        self.lines: list[str] = []
        self.figures: list[ChatFigure] = []
        self.excerpts: list[ChatExcerpt] = []

    def line(self, text: str = "") -> None:
        self.lines.append(text)

    def figure(
        self,
        label: str,
        text: str,
        *,
        value: CellValue,
        unit: Unit | str | None,
        source: ChatFigureSource,
        ticker: str | None = None,
        metric_id: str | None = None,
        line_item: str | None = None,
        basis: Basis | None = None,
        period_end: date | None = None,
        tag: str | None = None,
        accession: str | None = None,
        note: CellNote | None = None,
        choice: bool = False,
        extra: str = "",
    ) -> str:
        """Register one figure and return its line: `[f3] label (period): text; provenance`.

        `text` is the figure as the page shows it. A null is "—" or "n/m" with its reason in
        words; a real value with a note says the note. `extra` is anything else worth a clause
        (a sector percentile, a restatement), printed after the provenance.
        """
        fid = self.ids.next_figure()
        unit_value = unit.value if isinstance(unit, Unit) else unit
        self.figures.append(
            ChatFigure(
                id=fid,
                label=label,
                text=text,
                value=value,
                unit=unit_value,
                source=source,
                ticker=ticker,
                metric_id=metric_id,
                line_item=line_item,
                basis=basis,
                period_end=period_end,
                tag=tag,
                accession=accession,
                note=note,
                choice=choice,
            )
        )
        where = period_words(basis, period_end)
        head = f"[{fid}] {label}" + (f" ({where})" if where else "")
        parts = [f"{head}: {text}"]
        if value is None:
            parts[0] += f" ({reason(note)})"
        elif note is not None:
            # A real value's note: the cell's own sentence says more than the code's.
            parts.append(f"note: {note.message.strip() or reason(note)}")
        if choice:
            parts.append("rests on chosen assumptions: a choice, not a fact")
        if tag:
            parts.append(f"XBRL tag {tag}")
        if accession:
            parts.append(f"accession {accession}")
        if extra:
            parts.append(extra)
        return "; ".join(parts)

    def add(self, label: str, text: str, **kwargs: Any) -> None:
        """`figure()`, with its line added to the text."""
        self.lines.append(self.figure(label, text, **kwargs))

    def excerpt(
        self,
        *,
        ticker: str,
        accession: str,
        document: str,
        section: str | None,
        start: int,
        end: int,
        text: str,
    ) -> str:
        """Register a verbatim filing excerpt and return its line: `[e2] "…" (where)`."""
        eid = self.ids.next_excerpt()
        self.excerpts.append(
            ChatExcerpt(
                id=eid,
                ticker=ticker,
                accession=accession,
                document=document,
                section=section,
                start=start,
                end=end,
                text=text,
            )
        )
        where = f"section {section}, " if section else ""
        return (
            f"[{eid}] “{text}” ({where}{document}, accession {accession}, "
            f"characters {fmt.format_count(start)} to {fmt.format_count(end)})"
        )

    def output(self, summary: str, view: dict[str, Any] | None = None) -> ToolOutput:
        return ToolOutput(
            text="\n".join(self.lines).strip(),
            summary=summary,
            figures=self.figures,
            excerpts=self.excerpts,
            view=view,
        )


def count_words(n: int, one: str, many: str | None = None) -> str:
    """ "14 figures", "1 figure": a step row's summary."""
    return f"{fmt.format_count(n)} {one if n == 1 else (many or one + 's')}"
