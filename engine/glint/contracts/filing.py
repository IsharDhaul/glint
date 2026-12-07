"""`GET /api/filings/{ticker}/text` (WT-45): the latest annual report's sections and excerpts.

The body is `glint text`'s extraction (`glint.filingtext.models.FilingText`): every excerpt is
verbatim with its offsets, and anything that couldn't be found is null with a reason code. The
API never fetches a filing: it serves what `glint text TICKER` (or a research report) already
fetched into `raw/sec-text`, and says why when there is nothing to serve.
"""

from typing import Literal

from pydantic import Field

from glint.contracts.api import ApiResponse
from glint.filingtext.models import FilingText

FilingNullReason = Literal["synthetic_build", "not_fetched", "unavailable"]
"""- `synthetic_build`: synthetic companies have no filings.
- `not_fetched`: the filing exists but its documents aren't on this machine yet.
- `unavailable`: no SEC bulk download, the ticker isn't in SEC's list, or no annual report."""


class FilingTextResponse(ApiResponse):
    ticker: str
    filing: FilingText | None
    null_reason: FilingNullReason | None = Field(description="Why `filing` is null; else null")
    message: str | None = Field(description="What to do about it, in a sentence; else null")
