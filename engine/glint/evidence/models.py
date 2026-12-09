"""What `glint evidence` produces (WT-65): evidence items that an agent cites by id.

One shape for every item, so a reviewer (and WT-66's kill-criteria check) reads them the same way:

- `id`: stable and readable. A filing is `filing:<accession>`. An item with text is
  `<kind>:<accession>:<document>:<start>-<end>`, where accession and document name the file that
  holds the text and the offsets index its plain text (WT-24's `blocks.py`), so
  `document_text[start:end] == text`, verbatim. The same filing read again gives the same ids.
- `accession`, `form`, `accepted_at`: the filing the item belongs to. `accepted_at` is EDGAR's
  acceptance time, never a period end.
- `available_from`: the first session whose decisions may use it (`availability.py`).
- `kind`: what it is (below). `text`: verbatim, or null for a bare filing.
- `label`: a model's choice where there is one, marked as a choice. The quote is the fact.

Kinds:
- `filing`: a 10-K, 10-Q, 8-K (items 2.02, 7.01, 8.01) or an amendment, accepted since the date.
- `press_release`: the 8-K exhibit recognised as a press release; `text` is its headline.
- `risk_heading_added`: a risk-factor heading in this 10-K that the previous 10-K didn't have.
- `risk_heading_removed`: a heading the previous 10-K had and this one doesn't; its text and
  offsets are in the previous 10-K (`source_accession`), and `accession` is the new 10-K.
- `guidance`: a press-release sentence (or table row) the model labelled as guidance. A row
  carries `context`, the prose just before its table, because a row alone doesn't say what period
  it is for.
"""

from datetime import date, datetime
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class EvidenceKind(StrEnum):
    FILING = "filing"
    PRESS_RELEASE = "press_release"
    RISK_HEADING_ADDED = "risk_heading_added"
    RISK_HEADING_REMOVED = "risk_heading_removed"
    GUIDANCE = "guidance"


class GuidanceLabel(StrEnum):
    """How a guidance sentence relates to the company's earlier outlook, as the release says it."""

    RAISED = "raised"
    LOWERED = "lowered"
    REAFFIRMED = "reaffirmed"
    ISSUED = "issued"
    WITHDRAWN = "withdrawn"


class Span(_Model):
    """Text in one document of one filing: `document_text[start:end] == text`."""

    accession: str
    document: str
    start: int
    end: int
    text: str


class ModelChoice(_Model):
    """A label a model chose. Never a fact: the quote it labels is the fact."""

    value: GuidanceLabel
    choice: Literal[True] = Field(default=True, description="Always true: a model's choice")
    model: str
    prompt_version: str


class EvidenceItem(_Model):
    id: str
    kind: EvidenceKind
    accession: str
    form: str
    items: list[str] = Field(description="8-K items, e.g. ['2.02', '9.01']; empty otherwise")
    accepted_at: datetime | None = Field(description="EDGAR acceptance time (UTC)")
    filing_date: date
    available_from: date = Field(description="First session whose decisions may use this item")
    availability: str = Field(description="Why that session, in words")
    url: str = Field(description="The document on EDGAR (the filing index for a bare filing)")
    document: str | None
    start: int | None
    end: int | None
    text: str | None = Field(description="Verbatim: the document's text at [start, end)")
    source_accession: str | None = Field(
        default=None, description="Where the text is, when it isn't `accession` (a removed heading)"
    )
    compared_to: str | None = Field(
        default=None, description="The previous 10-K a risk heading was compared with"
    )
    level: int | None = Field(default=None, description="Risk heading: 1 a group, 2 one risk")
    context: Span | None = Field(
        default=None, description="Guidance in a table row: the prose just before the table"
    )
    label: ModelChoice | None = None


class FilingNote(_Model):
    """What was found (or not) in one filing, in words: never a guess."""

    accession: str
    code: str
    message: str


class LabelRun(_Model):
    """The guidance labelling of one press release."""

    accession: str
    document: str
    status: Literal["labelled", "not_run", "failed"]
    reason: str | None
    model: str | None
    prompt_version: str | None
    units: int
    units_cut: int = Field(description="Units past `max_units`, not sent")
    labelled: int
    dropped: list[str] = Field(description="Quotes dropped: not verbatim in the named unit")
    cost_usd: float
    cache_hits: int


class EvidenceReport(_Model):
    ticker: str
    cik: str
    company_name: str
    since: date
    submissions_as_of: str = Field(description="The SEC bulk download the filing list comes from")
    covered_from: date | None = Field(
        description="The oldest filing in the submissions index's recent block; null if empty"
    )
    complete: bool = Field(description="False when `since` is older than the recent block")
    calendar: str = Field(description="Where the session calendar comes from")
    items: list[EvidenceItem]
    notes: list[FilingNote]
    labels: list[LabelRun]
