"""Filings since a date (WT-65 step 1). Pure.

From a company's submissions document (`filings.recent`, as in the SEC bulk `submissions.zip`):
form, accession, acceptance time, filing date and 8-K items. Which forms and items count is in
`config/evidence.yaml`. "Since a date" reads the acceptance time in New York, never a period end:
a 10-Q for the quarter ended in May but accepted on 2 June is a June filing.

The `recent` block holds at least the last year of filings (or the last 1,000). When the date
asked for is older than its oldest filing, the list may be missing older ones, and the result
says so (`complete=False`) rather than implying it covers them (principle 6).
"""

from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any

from glint.evidence.config import EvidenceConfig
from glint.filingtext.locate import FilingRef


@dataclass(frozen=True)
class FilingEvent:
    """One filing as the submissions index lists it."""

    cik: str  # 10 digits
    accession: str
    form: str
    filing_date: date
    accepted_at: datetime | None  # UTC; None when the index has no acceptance time
    report_date: date | None
    items: tuple[str, ...]  # 8-K items ("2.02", "9.01"); empty for other forms
    primary_document: str
    description: str  # the index's description of the primary document

    def ref(self) -> FilingRef:
        """The same filing as WT-24's fetcher names it."""
        return FilingRef(
            cik=self.cik,
            accession=self.accession,
            form=self.form,
            filed=self.filing_date,
            report_date=self.report_date,
            primary_document=self.primary_document,
        )

    @property
    def index_url(self) -> str:
        return self.ref().index_url

    def document_url(self, name: str) -> str:
        return self.ref().document_url(name)


@dataclass(frozen=True)
class FilingList:
    filings: list[FilingEvent]  # kept filings since the date, oldest first
    covered_from: date | None  # the oldest filing date in the recent block
    complete: bool  # False: the date is older than the recent block reaches


def parse_accepted(value: str | None) -> datetime | None:
    """EDGAR's `acceptanceDateTime` ("2026-09-10T20:06:14.000Z", UTC) as an aware datetime."""
    if not value:
        return None
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=UTC)


def _items(value: str | None) -> tuple[str, ...]:
    return tuple(x.strip() for x in (value or "").split(",") if x.strip())


def _date(value: str | None) -> date | None:
    return date.fromisoformat(value) if value else None


def events(submission: dict[str, Any]) -> list[FilingEvent]:
    """Every filing in the `recent` block, oldest first (ties by accession)."""
    rec: dict[str, list[Any]] = submission.get("filings", {}).get("recent", {})
    return page_events(submission["cik"], rec)


def page_events(cik_value: object, rec: dict[str, list[Any]]) -> list[FilingEvent]:
    """Every filing in one columnar block (`recent`, or an older page such as
    `CIK0000320193-submissions-001.json`), oldest first."""
    cik = f"{int(str(cik_value)):010d}"
    forms: list[str] = rec.get("form", [])
    n = len(forms)

    def col(name: str) -> list[Any]:
        return rec.get(name) or [None] * n

    acc, filed, accepted = col("accessionNumber"), col("filingDate"), col("acceptanceDateTime")
    report, items, primary, desc = (
        col("reportDate"),
        col("items"),
        col("primaryDocument"),
        col("primaryDocDescription"),
    )
    out = [
        FilingEvent(
            cik=cik,
            accession=acc[i],
            form=forms[i],
            filing_date=date.fromisoformat(filed[i]),
            accepted_at=parse_accepted(accepted[i]),
            report_date=_date(report[i]),
            items=_items(items[i]),
            primary_document=primary[i] or "",
            description=desc[i] or "",
        )
        for i in range(n)
    ]
    return sorted(out, key=lambda f: (f.accepted_at or _midnight(f.filing_date), f.accession))


def _midnight(d: date) -> datetime:
    return datetime(d.year, d.month, d.day, tzinfo=UTC)


def kept(event: FilingEvent, cfg: EvidenceConfig) -> bool:
    """A periodic report (or its amendment), or an 8-K carrying one of the configured items."""
    rules = cfg.filings
    if event.form in rules.periodic_forms:
        return True
    if event.form in rules.current_forms:
        return any(i in rules.current_items for i in event.items)
    return False


def accepted_day(event: FilingEvent, cfg: EvidenceConfig) -> date:
    """The New York date the filing was accepted (its filing date when no time is known)."""
    if event.accepted_at is None:
        return event.filing_date
    return event.accepted_at.astimezone(cfg.availability.zone).date()


def filings_since(submission: dict[str, Any], since: date, cfg: EvidenceConfig) -> FilingList:
    """Kept filings accepted on or after `since` (New York date), oldest first."""
    all_events = events(submission)
    covered_from = min((e.filing_date for e in all_events), default=None)
    has_more = bool(submission.get("filings", {}).get("files"))
    complete = not has_more or (covered_from is not None and covered_from < since)
    chosen = [e for e in all_events if kept(e, cfg) and accepted_day(e, cfg) >= since]
    return FilingList(filings=chosen, covered_from=covered_from, complete=complete)


def previous_annual(
    submission: dict[str, Any],
    before: FilingEvent,
    cfg: EvidenceConfig,
    older: list[FilingEvent] | None = None,
) -> FilingEvent | None:
    """The latest original annual report (no amendment) accepted before `before`, from the
    `recent` block and the `older` pages' filings when given."""
    earlier = [
        e
        for e in [*(older or []), *events(submission)]
        if e.form in cfg.filings.annual_forms
        and e.accession != before.accession
        and (e.accepted_at or _midnight(e.filing_date))
        < (before.accepted_at or _midnight(before.filing_date))
    ]
    earlier.sort(key=lambda e: (e.accepted_at or _midnight(e.filing_date), e.accession))
    return earlier[-1] if earlier else None
