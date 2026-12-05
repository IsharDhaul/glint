"""What `glint text` produces for one filing (WT-24). Stored as `extract-<version>.json`.

Offsets: every `start`/`end` indexes the plain text of the named document as `blocks.py` builds
it (extractor version `extractor_version`), so `text[start:end] == excerpt.text`. A value that
couldn't be found is null with a reason code (principle 3), never a guess.

Reason codes:
- `no_section`: the section that holds it (business, risk factors) wasn't found in this filing.
- `not_in_form`: the form has no such section (a 10-Q has no business description).
- `not_found`: the section exists, but nothing in it matched the rule.
- `too_long`: the first sentence is longer than `one_liner.max_chars`: not a one-liner.

`customers`, `expiries` and `keywords` are null (reason in `searched_null_reason`) when no
document had any section to search; an empty list means searched and none found.
"""

from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict

NullReason = Literal["no_section", "not_in_form", "not_found", "too_long"]


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Excerpt(_Model):
    accession: str
    document: str  # file name within the filing
    section: str | None  # section key, None when outside every section
    start: int
    end: int
    text: str  # verbatim: the document text at [start, end)


class DocumentInfo(_Model):
    name: str
    type: str  # "10-K", "EX-99.1", ...
    read: bool  # whether its text was sectioned and searched
    reason: str  # why it was (or wasn't) read
    chars: int  # length of its plain text
    sha256: str  # of the bytes SEC served


class SectionInfo(_Model):
    document: str
    key: str  # unique in the filing: "1A", "II-1A", "H12", "EX-99.1/H5"
    title: str  # the heading, verbatim
    start: int
    body_start: int
    end: int
    mode: Literal["item", "heading"]


class RiskHeading(_Model):
    excerpt: Excerpt
    level: int  # 1 = a group heading ("Macroeconomic and Industry Risks"), 2 = one risk


class CustomerMention(_Model):
    excerpt: Excerpt  # the sentence
    percents: list[Excerpt]  # each percentage as written ("22%"), with its own offsets


class Expiry(_Model):
    excerpt: Excerpt  # the sentence
    date: Excerpt  # the date phrase inside it, e.g. "March 2031"


class KeywordCount(_Model):
    keyword: str
    total: int
    by_section: dict[str, int]
    boilerplate_skipped: int  # hits inside known boilerplate sentences, left out of `total`


class FilingText(_Model):
    cik: str
    company_name: str | None  # SEC name; the one-liner prefers sentences that open with it
    accession: str
    form: str
    filed: date
    report_date: date | None
    primary_document: str
    url: str  # the primary document on EDGAR
    extractor_version: str
    documents: list[DocumentInfo]
    sections: list[SectionInfo]
    one_liner: Excerpt | None
    one_liner_null_reason: NullReason | None
    risk_headings: list[RiskHeading]
    risk_headings_null_reason: NullReason | None
    customers: list[CustomerMention] | None
    expiries: list[Expiry] | None
    keywords: list[KeywordCount] | None
    searched_null_reason: NullReason | None
