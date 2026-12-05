"""One filing's documents to a `FilingText` (WT-24 steps 2-3). Pure: bytes in, model out.

Documents read:
- The primary document, always. 10-K, 10-Q and 20-F are sectioned by Item when they have enough
  Item headings, otherwise by headings (an integrated 20-F).
- A 40-F's EX-99 exhibits, when their opening text names an annual information form, an MD&A or
  financial statements, and doesn't name a consent or certification first. Their sections are
  keyed `<exhibit type>/<key>` so keys stay unique within the filing.
"""

import hashlib
from dataclasses import dataclass
from functools import cache
from pathlib import Path

from glint.filingtext.blocks import html_to_doctext
from glint.filingtext.config import ExhibitRules, FilingTextConfig
from glint.filingtext.extract import (
    ReadDocument,
    business_ranges,
    customer_sentences,
    expiry_sentences,
    keyword_counts,
    one_liner,
    paragraph_runs,
    risk_headings,
    risk_range,
)
from glint.filingtext.locate import FilingRef
from glint.filingtext.models import (
    CustomerMention,
    DocumentInfo,
    Excerpt,
    Expiry,
    FilingText,
    KeywordCount,
    NullReason,
    RiskHeading,
    SectionInfo,
)
from glint.filingtext.sections import Section, find_sections, furniture

EXTRACTOR_VERSION = 2
"""The extractor's own version, bumped when what it produces changes on purpose. The cache key
also carries the config file's fingerprint and a hash of the extractor's source, so an edit to
either can never serve an old extraction, even when nobody remembers to bump this."""

NOT_FETCHED = "not fetched"

_SOURCES = ("blocks.py", "sections.py", "extract.py", "pipeline.py", "models.py")


@cache
def source_fingerprint() -> str:
    h = hashlib.sha256()
    for name in _SOURCES:
        h.update((Path(__file__).parent / name).read_bytes())
    return h.hexdigest()[:8]


def extractor_version(cfg: FilingTextConfig) -> str:
    return f"v{EXTRACTOR_VERSION}-{cfg.fingerprint}-{source_fingerprint()}"


@dataclass(frozen=True)
class SourceDocument:
    name: str
    type: str
    raw: bytes | None  # None: it couldn't be fetched (`missing` says why)
    missing: str | None = None


def exhibit_verdict(opening: str, rules: ExhibitRules) -> tuple[bool, str]:
    """Whether a 40-F EX-99 exhibit is read, and why: the first rule phrase in its opening text
    decides."""
    low = opening[: rules.opening_chars].lower().replace("’", "'")
    hits: list[tuple[int, bool, str]] = []
    for phrase in rules.count:
        i = low.find(phrase.lower().replace("’", "'"))
        if i >= 0:
            hits.append((i, True, phrase))
    for phrase in rules.skip:
        i = low.find(phrase.lower())
        if i >= 0:
            hits.append((i, False, phrase))
    if not hits:
        return False, "names no annual information form, MD&A or financial statements"
    _, keep, phrase = min(hits)
    return keep, f"opening text names {phrase!r}"


def _prefixed(sections: list[Section], prefix: str | None) -> list[Section]:
    if prefix is None:
        return sections
    return [
        Section(f"{prefix}/{s.key}", s.title, s.start, s.body_start, s.end, s.mode, s.extent)
        for s in sections
    ]


def read_documents(
    filing: FilingRef, sources: list[SourceDocument], cfg: FilingTextConfig
) -> tuple[list[ReadDocument], list[DocumentInfo]]:
    read: list[ReadDocument] = []
    infos: list[DocumentInfo] = []
    type_counts: dict[str, int] = {}
    for src in sources[1:]:
        type_counts[src.type] = type_counts.get(src.type, 0) + 1
    seen_types: dict[str, int] = {}
    for n, src in enumerate(sources):
        if src.raw is None:
            infos.append(
                DocumentInfo(
                    name=src.name,
                    type=src.type,
                    read=False,
                    reason=f"{NOT_FETCHED}: {src.missing}",
                    chars=0,
                    sha256="",
                )
            )
            continue
        doc = html_to_doctext(src.raw)
        sha = hashlib.sha256(src.raw).hexdigest()
        if n == 0:
            keep, reason = True, "primary document"
        else:
            keep, reason = exhibit_verdict(doc.text, cfg.forty_f_exhibits)
        infos.append(
            DocumentInfo(
                name=src.name,
                type=src.type,
                read=keep,
                reason=reason,
                chars=len(doc.text),
                sha256=sha,
            )
        )
        if not keep:
            continue
        skip = frozenset(furniture(doc, cfg.sections))
        form = filing.form if n == 0 else "40-F exhibit"
        sections = find_sections(doc, cfg.sections, form=form, skip=set(skip))
        prefix: str | None = None
        if n > 0:  # exhibits sharing a type ("EX-99") get "#2", "#3" so keys stay unique
            seen_types[src.type] = seen_types.get(src.type, 0) + 1
            k = seen_types[src.type]
            prefix = src.type if type_counts[src.type] == 1 else f"{src.type}#{k}"
        sections = _prefixed(sections, prefix)
        read.append(
            ReadDocument(src.name, src.type, doc, skip, sections, paragraph_runs(doc, skip))
        )
    return read, infos


def extract_filing(
    filing: FilingRef,
    sources: list[SourceDocument],
    cfg: FilingTextConfig,
    company_name: str | None = None,
) -> FilingText:
    docs, infos = read_documents(filing, sources, cfg)
    acc = filing.accession

    def excerpt(rd: ReadDocument, start: int, end: int) -> Excerpt:
        sec = rd.section_at(start)
        return Excerpt(
            accession=acc,
            document=rd.name,
            section=sec.key if sec else None,
            start=start,
            end=end,
            text=rd.doc.text[start:end],
        )

    sections = [
        SectionInfo(
            document=rd.name,
            key=s.key,
            title=s.title,
            start=s.start,
            body_start=s.body_start,
            end=s.end,
            mode=s.mode,
        )
        for rd in docs
        for s in rd.sections
    ]

    ranges, biz_reason = business_ranges(docs, filing.form, cfg)
    one: Excerpt | None = None
    one_reason: NullReason | None = biz_reason
    if biz_reason is None:
        hit, one_reason = one_liner(ranges, cfg, company_name)
        if hit is not None:
            rd, _, s, e = hit
            one = excerpt(rd, s, e)

    risks: list[RiskHeading] = []
    rr, risk_reason = risk_range(docs, filing.form, cfg)
    if rr is not None:
        rd, _, lo, hi = rr
        risks = [
            RiskHeading(excerpt=excerpt(rd, s, e), level=lv)
            for s, e, lv in risk_headings(rd, lo, hi, cfg)
        ]
        risk_reason = None if risks else "not_found"

    customers: list[CustomerMention] = []
    expiries: list[Expiry] = []
    seen_customer: set[str] = set()
    seen_expiry: set[str] = set()
    for rd in docs:
        for s, e, pcts in customer_sentences(rd, cfg):
            text = rd.doc.text[s:e]
            if text in seen_customer or len(customers) >= cfg.customers.max_results:
                continue
            seen_customer.add(text)
            customers.append(
                CustomerMention(
                    excerpt=excerpt(rd, s, e), percents=[excerpt(rd, a, b) for a, b in pcts]
                )
            )
        for s, e, ds, de in expiry_sentences(rd, cfg):
            text = rd.doc.text[s:e]
            if text in seen_expiry or len(expiries) >= cfg.expiries.max_results:
                continue
            seen_expiry.add(text)
            expiries.append(Expiry(excerpt=excerpt(rd, s, e), date=excerpt(rd, ds, de)))

    keywords = [
        KeywordCount(keyword=kw, total=total, by_section=by, boilerplate_skipped=skipped)
        for kw, total, by, skipped in keyword_counts(docs, cfg)
    ]

    # Nothing to search without sections: missing, not "none found" (principle 3).
    searched = any(rd.sections for rd in docs)
    found_reason: NullReason | None = None if searched else "no_section"
    return FilingText(
        cik=filing.cik,
        company_name=company_name,
        accession=acc,
        form=filing.form,
        filed=filing.filed,
        report_date=filing.report_date,
        primary_document=filing.primary_document,
        url=filing.document_url(filing.primary_document),
        extractor_version=extractor_version(cfg),
        documents=infos,
        sections=sections,
        one_liner=one,
        one_liner_null_reason=one_reason if one is None else None,
        risk_headings=risks,
        risk_headings_null_reason=risk_reason if not risks else None,
        customers=customers if searched else None,
        expiries=expiries if searched else None,
        keywords=keywords if searched else None,
        searched_null_reason=found_reason,
    )
