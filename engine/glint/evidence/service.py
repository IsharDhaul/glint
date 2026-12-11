"""Ticker and date to evidence items (WT-65 step 6).

1. The company and its filings come from the newest SEC bulk download (`raw/sec/`), as WT-24's
   `glint text` reads them: `company_tickers_exchange.json` and `submissions.zip`.
2. Filings since the date (`filings.py`), each available from a session (`availability.py`, on
   the broker's calendar).
3. An 8-K's documents are fetched once through `core/http.py` into `raw/sec-text` (`fetch.py`);
   its press release is found by content (`release.py`), and its guidance sentences labelled by
   the fast model when a model gateway is given (`guidance.py`), as the caller's `Work` (a
   person's `glint evidence` is `requested` and never held back by the spend ladder). Given a
   `BatchRun` not yet submitted, each label call is queued in it instead (the report is then a
   collection pass: its releases say `queued in a batch` and it is thrown away), and the same
   call asked after the batch ends takes the batch's answer, grounded as a live one.
4. A 10-K's risk headings are compared with the previous 10-K's (`risk.py`), both extracted by
   WT-24's `filingtext`.

Everything after the fetch reads files on disk. A filing whose documents are all cached reads
with no network and no contact address.
"""

import zipfile
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

import orjson

from glint.core.errors import GlintError
from glint.core.http import SecGateway
from glint.core.paths import Paths
from glint.evidence.availability import Calendar, available_from
from glint.evidence.config import EvidenceConfig, load_config
from glint.evidence.fetch import (
    PressRelease,
    cached_current_report,
    fetch_current_report,
    press_release,
)
from glint.evidence.filings import FilingEvent, filings_since, page_events, previous_annual
from glint.evidence.guidance import (
    GuidanceAnswer,
    Labelling,
    collecting,
    label_release,
    queue_release,
)
from glint.evidence.models import (
    EvidenceItem,
    EvidenceKind,
    EvidenceReport,
    FilingNote,
    LabelRun,
    ModelChoice,
    Span,
)
from glint.evidence.release import (
    headline,
)
from glint.evidence.risk import diff_headings
from glint.filingtext.blocks import html_to_doctext
from glint.filingtext.config import FilingTextConfig
from glint.filingtext.config import load_config as load_text_config
from glint.filingtext.fetch import FetchedFiling, cached_filing, fetch_filing
from glint.filingtext.locate import read_submission_doc
from glint.filingtext.models import FilingText
from glint.filingtext.service import Company, FilingTextError, extract_folder
from glint.filingtext.service import resolve_company as _resolve_company
from glint.ingest.sec.download import latest_folder
from glint.llm.batch import BatchRun
from glint.llm.client import Completion, Gateway
from glint.llm.ladder import Work
from glint.llm.prompts import Prompt

BATCH_QUEUED = "queued in a batch: labelled once the batch ends"
"""A label run's reason in a collection pass's report, which is thrown away (never shown)."""


class EvidenceError(FilingTextError):
    """The company or its filings can't be found; the message says what to do."""

    code = "EVIDENCE_ERROR"


def resolve_company(ticker: str, paths: Paths) -> Company:
    return _resolve_company(ticker, paths)


def load_submission(company: Company, paths: Paths) -> tuple[dict[str, Any], str]:
    """The company's submissions document and the bulk folder it came from."""
    folder = latest_folder(paths.sec_raw)
    if folder is None:
        raise EvidenceError(f"no SEC bulk download in {paths.sec_raw}: run `glint ingest sec`")
    sub = read_submission_doc(folder / "submissions.zip", company.cik)
    if sub is None:
        raise EvidenceError(f"{company.ticker}: no submissions for CIK {company.cik}")
    return sub, folder.name


def older_filings(sub: dict[str, Any], paths: Paths) -> tuple[list[FilingEvent], list[str]]:
    """The filings on the index's older pages (`files`), read from the same bulk zip, and the
    names of any page the zip doesn't hold."""
    pages: list[dict[str, Any]] = sub.get("filings", {}).get("files") or []
    if not pages:
        return [], []
    folder = latest_folder(paths.sec_raw)
    assert folder is not None  # load_submission found it
    out: list[FilingEvent] = []
    missing: list[str] = []
    with zipfile.ZipFile(folder / "submissions.zip") as zf:
        names = set(zf.namelist())
        for page in pages:
            name = str(page.get("name", ""))
            if name not in names:
                missing.append(name)
                continue
            out.extend(page_events(sub["cik"], orjson.loads(zf.read(name))))
    return out, missing


# --- items --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class When:
    session: date
    why: str


def _when(f: FilingEvent, cal: Calendar, cfg: EvidenceConfig) -> When:
    s, why = available_from(f.accepted_at, f.filing_date, cal.sessions, cfg.availability)
    return When(s, why)


def _item(
    f: FilingEvent,
    when: When,
    kind: EvidenceKind,
    *,
    document: str | None = None,
    start: int | None = None,
    end: int | None = None,
    text: str | None = None,
    source: FilingEvent | None = None,
    **extra: object,
) -> EvidenceItem:
    """`source`: the filing the text is in, when it isn't `f` (a heading the new 10-K removed is
    quoted from the earlier one)."""
    held = source or f
    source_accession = None if source is None else source.accession
    if document is None:
        item_id, url = f"{kind.value}:{f.accession}", f.index_url
    else:
        item_id = f"{kind.value}:{held.accession}:{document}:{start}-{end}"
        url = held.ref().document_url(document)
    return EvidenceItem.model_validate(
        {
            "id": item_id,
            "kind": kind,
            "accession": f.accession,
            "form": f.form,
            "items": list(f.items),
            "accepted_at": f.accepted_at,
            "filing_date": f.filing_date,
            "available_from": when.session,
            "availability": when.why,
            "url": url,
            "document": document,
            "start": start,
            "end": end,
            "text": text,
            "source_accession": source_accession,
            **extra,
        }
    )


# --- 8-K: the press release and its guidance ----------------------------------------------------


@dataclass
class Collected:
    items: list[EvidenceItem]
    notes: list[FilingNote]
    labels: list[LabelRun]


def label_press_release(
    labeller: Gateway,
    release: PressRelease,
    *,
    company: str,
    form: str,
    accession: str,
    cfg: EvidenceConfig,
    prompt: Prompt | None = None,
    run_id: str | None = None,
    work: Work = Work.REQUESTED,
) -> tuple[Labelling, Completion[GuidanceAnswer]]:
    """One model call over the release's units: the same inputs from `glint evidence`, the eval
    and the recording suite, so a recording or an eval score is about what the command sends."""
    doc, document = release.doc, release.choice.document
    if doc is None or document is None:
        raise EvidenceError(f"{accession}: no press release to label")
    return label_release(
        labeller,
        company=company,
        document=f"{document.type} of {form}",
        text=doc.text,
        units=release.units(cfg),
        rules=cfg.guidance,
        prompt=prompt,
        run_id=run_id,
        ref_id=f"{accession}/{document.name}",
        work=work,
    )


def queue_press_release(
    batch: BatchRun,
    release: PressRelease,
    *,
    company: str,
    form: str,
    accession: str,
    cfg: EvidenceConfig,
    work: Work,
) -> bool:
    """Queue in `batch` exactly the call `label_press_release` makes (the same request, so the
    batch's answer is the one the later call takes). False: it won't batch (see `queue_release`)."""
    doc, document = release.doc, release.choice.document
    if doc is None or document is None:
        raise EvidenceError(f"{accession}: no press release to label")
    return queue_release(
        batch,
        company=company,
        document=f"{document.type} of {form}",
        text=doc.text,
        units=release.units(cfg),
        rules=cfg.guidance,
        work=work,
        ref_id=f"{accession}/{document.name}",
    )


def _label_run(
    f: FilingEvent, document: str, lab: Labelling | None, reason: str | None
) -> LabelRun:
    if lab is None:
        return LabelRun(
            accession=f.accession,
            document=document,
            status="not_run",
            reason=reason,
            model=None,
            prompt_version=None,
            units=0,
            units_cut=0,
            labelled=0,
            dropped=[],
            cost_usd=0.0,
            cache_hits=0,
        )
    return LabelRun(
        accession=f.accession,
        document=document,
        status="labelled" if lab.ok else "failed",
        reason=lab.reason,
        model=lab.model,
        prompt_version=lab.prompt_version,
        units=lab.units_sent,
        units_cut=lab.units_cut,
        labelled=len(lab.spans),
        dropped=lab.dropped,
        cost_usd=lab.cost_usd,
        cache_hits=1 if lab.cache_hit else 0,
    )


def current_report_items(
    f: FilingEvent,
    fetched: FetchedFiling,
    out: Collected,
    *,
    when: When,
    company: Company,
    cfg: EvidenceConfig,
    labeller: Gateway | None,
    run_id: str | None = None,
    no_llm_reason: str = "no model gateway (--no-llm)",
    work: Work = Work.REQUESTED,
    batch: BatchRun | None = None,
) -> None:
    release = press_release(fetched, cfg)
    choice, doc = release.choice, release.doc
    if choice.document is None or doc is None:
        out.notes.append(
            FilingNote(accession=f.accession, code="no_press_release", message=choice.reason)
        )
        return
    if choice.also_matching:
        out.notes.append(
            FilingNote(
                accession=f.accession,
                code="press_release_also",
                message=f"used {choice.reason}; also matching: {', '.join(choice.also_matching)}",
            )
        )
    name = choice.document.name
    head = headline(doc)
    if head is None:
        first = next(iter(release.units(cfg)), None)
        if first is not None:
            head = (first.start, first.end)
            out.notes.append(
                FilingNote(
                    accession=f.accession,
                    code="press_release_no_headline",
                    message=f"{name}: no larger or bold block; its first sentence is quoted",
                )
            )
    if head is None:
        out.notes.append(
            FilingNote(accession=f.accession, code="press_release_empty", message=f"{name}: empty")
        )
    else:
        s, e = head
        out.items.append(
            _item(
                f,
                when,
                EvidenceKind.PRESS_RELEASE,
                document=name,
                start=s,
                end=e,
                text=doc.text[s:e],
            )
        )
    out.notes.append(FilingNote(accession=f.accession, code="press_release", message=choice.reason))
    if labeller is None:
        out.labels.append(_label_run(f, name, None, no_llm_reason))
        return
    if collecting(batch, work):
        assert batch is not None
        queue_press_release(
            batch, release, company=company.name, form=f.form, accession=f.accession, cfg=cfg,
            work=work,
        )  # fmt: skip
        out.labels.append(_label_run(f, name, None, BATCH_QUEUED))
        return
    lab, _ = label_press_release(
        labeller,
        release,
        company=company.name,
        form=f.form,
        accession=f.accession,
        cfg=cfg,
        run_id=run_id,
        work=work,
    )
    out.labels.append(_label_run(f, name, lab, None))
    for sp in lab.spans:
        ctx = None
        if sp.unit.context is not None:
            cs, ce = sp.unit.context
            ctx = Span(accession=f.accession, document=name, start=cs, end=ce, text=doc.text[cs:ce])
        out.items.append(
            _item(
                f,
                when,
                EvidenceKind.GUIDANCE,
                document=name,
                start=sp.start,
                end=sp.end,
                text=doc.text[sp.start : sp.end],
                context=ctx,
                label=ModelChoice(
                    value=sp.label, model=lab.model, prompt_version=lab.prompt_version
                ),
            )
        )


# --- 10-K: risk headings against the previous 10-K ----------------------------------------------


def annual_report_items(
    f: FilingEvent,
    out: Collected,
    *,
    prev: FilingEvent,
    new: FilingText,
    old: FilingText,
    when: When,
) -> None:
    for null_reason, which in (
        (new.risk_headings_null_reason, f.accession),
        (old.risk_headings_null_reason, old.accession),
    ):
        if null_reason is not None:
            out.notes.append(
                FilingNote(
                    accession=f.accession,
                    code="no_risk_headings",
                    message=f"{which}: risk headings {null_reason}; no comparison",
                )
            )
            return
    diff = diff_headings(new, old)
    out.notes.append(
        FilingNote(
            accession=f.accession,
            code="risk_headings_compared",
            message=f"{len(new.risk_headings)} headings against {len(old.risk_headings)} in"
            f" {old.accession}: {len(diff.added)} added, {len(diff.removed)} removed",
        )
    )
    for h in diff.added:
        x = h.excerpt
        out.items.append(
            _item(
                f,
                when,
                EvidenceKind.RISK_HEADING_ADDED,
                document=x.document,
                start=x.start,
                end=x.end,
                text=x.text,
                level=h.level,
                compared_to=old.accession,
            )
        )
    for h in diff.removed:
        x = h.excerpt
        out.items.append(
            _item(
                f,
                when,
                EvidenceKind.RISK_HEADING_REMOVED,
                document=x.document,
                start=x.start,
                end=x.end,
                text=x.text,
                level=h.level,
                source=prev,
                compared_to=old.accession,
            )
        )


# --- the report ---------------------------------------------------------------------------------


def _order(item: EvidenceItem) -> tuple[date, str, str, int, str]:
    accepted = item.accepted_at.isoformat() if item.accepted_at else item.filing_date.isoformat()
    kinds = list(EvidenceKind)
    return (
        item.available_from,
        accepted,
        item.accession,
        kinds.index(item.kind),
        f"{item.source_accession or ''}{item.start or 0:012d}",
    )


@dataclass
class _Fetched:
    current: dict[str, FetchedFiling]
    annual: dict[str, FetchedFiling]
    failed: dict[str, str]  # accession -> why it couldn't be fetched


async def _fetch_missing(
    current: list[FilingEvent],
    annual: list[FilingEvent],
    paths: Paths,
    sec: Callable[[], SecGateway],
) -> _Fetched:
    """Every 8-K (with exhibits) and 10-K from the cache, fetching what's missing through one
    SEC gateway. A filing that can't be fetched is listed in `failed`, never fatal."""
    got = _Fetched({}, {}, {})
    need_current = [f for f in current if cached_current_report(paths.raw_dir, f.ref()) is None]
    need_annual = [f for f in annual if cached_filing(paths.raw_dir, f.ref()) is None]
    if need_current or need_annual:
        async with sec() as gw:
            for f in need_current:
                try:
                    got.current[f.accession] = await fetch_current_report(
                        gw, paths.raw_dir, f.ref()
                    )
                except GlintError as exc:
                    got.failed[f.accession] = exc.message
            for f in need_annual:
                try:
                    got.annual[f.accession] = await fetch_filing(gw, paths.raw_dir, f.ref())
                except GlintError as exc:
                    got.failed[f.accession] = exc.message
    for f in current:
        if f.accession not in got.failed:
            got.current.setdefault(
                f.accession, _cached(cached_current_report(paths.raw_dir, f.ref()))
            )
    for f in annual:
        if f.accession not in got.failed:
            got.annual.setdefault(f.accession, _cached(cached_filing(paths.raw_dir, f.ref())))
    return got


async def build_report(
    ticker: str,
    since: date,
    *,
    paths: Paths,
    calendar: Calendar,
    sec: Callable[[], SecGateway],
    labeller: Gateway | None = None,
    cfg: EvidenceConfig | None = None,
    text_cfg: FilingTextConfig | None = None,
    run_id: str | None = None,
    no_llm_reason: str = "no model gateway (--no-llm)",
    work: Work = Work.REQUESTED,
    batch: BatchRun | None = None,
) -> EvidenceReport:
    """Every evidence item for `ticker` since `since`. `sec` makes the SEC gateway; it is opened
    only when a document still has to be fetched.

    `work` is what the label calls are part of (the default: a person asked, so the spend
    ladder never holds them back). `batch`, not yet submitted: the label calls are queued in it
    and the report is a collection pass (see the module's note)."""
    cfg = cfg or load_config()
    text_cfg = text_cfg or load_text_config()
    company = resolve_company(ticker, paths)
    sub, as_of = load_submission(company, paths)
    found = filings_since(sub, since, cfg)
    out = Collected([], [], [])

    # What has to be fetched: 8-Ks with their exhibits; each 10-K and the 10-K before it.
    current = [f for f in found.filings if f.form in cfg.filings.current_forms]
    annual = [f for f in found.filings if f.form in cfg.filings.annual_forms]
    older, missing_pages = older_filings(sub, paths) if annual else ([], [])
    previous = {f.accession: previous_annual(sub, f, cfg, older) for f in annual}
    annual_refs = list(annual) + [p for p in previous.values() if p is not None]
    got = await _fetch_missing(current, annual_refs, paths, sec)
    fetched_current, fetched_annual, failed = got.current, got.annual, got.failed

    def note_failed(f: FilingEvent, which: str) -> None:
        out.notes.append(
            FilingNote(
                accession=f.accession,
                code="not_fetched",
                message=f"{which} could not be fetched: {failed[which]}; retried on the next run",
            )
        )

    for f in found.filings:
        when = _when(f, calendar, cfg)
        out.items.append(_item(f, when, EvidenceKind.FILING))
        if f.form in cfg.filings.current_forms:
            if f.accession in failed:
                note_failed(f, f.accession)
                continue
            current_report_items(
                f,
                fetched_current[f.accession],
                out,
                when=when,
                company=company,
                cfg=cfg,
                labeller=labeller,
                run_id=run_id,
                no_llm_reason=no_llm_reason,
                work=work,
                batch=batch,
            )
        elif f.form in cfg.filings.annual_forms:
            prev = previous[f.accession]
            if prev is None:
                unread = (
                    f" (pages not in the bulk zip: {', '.join(missing_pages)})"
                    if (missing_pages)
                    else ""
                )
                out.notes.append(
                    FilingNote(
                        accession=f.accession,
                        code="no_previous_annual",
                        message="no earlier 10-K in the submissions index to compare risk"
                        f" headings{unread}",
                    )
                )
                continue
            if f.accession in failed or prev.accession in failed:
                note_failed(f, f.accession if f.accession in failed else prev.accession)
                continue
            try:
                new_text = extract_folder(fetched_annual[f.accession], text_cfg, company.name)
                old_text = extract_folder(fetched_annual[prev.accession], text_cfg, company.name)
            except GlintError as exc:
                out.notes.append(
                    FilingNote(
                        accession=f.accession,
                        code="risk_headings_unread",
                        message=f"risk headings not compared: {exc.message}",
                    )
                )
                continue
            annual_report_items(f, out, prev=prev, new=new_text, old=old_text, when=when)

    return EvidenceReport(
        ticker=company.ticker,
        cik=company.cik,
        company_name=company.name,
        since=since,
        submissions_as_of=as_of,
        covered_from=found.covered_from,
        complete=found.complete,
        calendar=calendar.source,
        items=sorted(out.items, key=_order),
        notes=out.notes,
        labels=out.labels,
    )


def _cached(f: FetchedFiling | None) -> FetchedFiling:
    if f is None:  # fetched above or already complete on disk
        raise EvidenceError("a filing's documents are missing after the fetch")
    return f


def document_text(folder: Path, name: str) -> str:
    """The plain text an item's offsets index."""
    return html_to_doctext((folder / name).read_bytes()).text


def report_json(report: EvidenceReport) -> bytes:
    return orjson.dumps(report.model_dump(mode="json"), option=orjson.OPT_INDENT_2)
