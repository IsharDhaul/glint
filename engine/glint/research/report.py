"""A research report: the digest, its claims and the narrative, put together (WT-29 steps 3–5).

`assemble` is pure. A report is `full` when at least one section has a narrative and `plain` when
none does; `plain_reason` then says why in a sentence. The plain report still carries every
section, every claim and the digest: only the prose is missing (step 4).

Each section lists its claims: those its prose uses (in the order it uses them), then the claims
of the digest parts the section is about, so a plain section still points at its figures.
"""

from datetime import datetime

from pydantic import BaseModel, ConfigDict

from glint.contracts.enums import ReportMode
from glint.contracts.llm import GroundingResult
from glint.contracts.research import Claim, ReportSection, ResearchReport
from glint.research.digest import Digest, Figure
from glint.research.narrative import PLAIN_MESSAGES, Narrative

PLAIN_SUFFIX = " Every figure is shown with its source; only the narrative is missing."


def section_figures(d: Digest) -> dict[str, list[Figure]]:
    """The digest figures each section is about (a fixed mapping, code not model)."""
    groups = {g.key: g.figures for g in d.key_figures}
    v = d.valuation
    comps = [f for g in v.comps.metrics for f in g.figures] if v.comps else []
    dcf = [*v.dcf.assumptions, *v.dcf.result, *v.dcf.inputs] if v.dcf else []
    history = [p for s in d.history for p in s.points]
    flags = [e for fl in d.flags for e in fl.evidence]
    customers = (
        [p for c in d.filing.customers for p in c.percents]
        if d.filing is not None and d.filing.customers
        else []
    )
    deadline = [d.catalysts.next_filing] if d.catalysts.next_filing is not None else []
    numbers = [
        *groups.get("financials", []),
        *groups.get("quality", []),
        *groups.get("growth", []),
        *groups.get("balance_sheet", []),
        *history,
    ]
    return {
        "business": [*groups.get("size", []), *customers],
        "industry": comps,
        "numbers": numbers,
        "valuation": [*groups.get("valuation", []), *comps, *dcf],
        "bull": [],
        "bear": flags,
        "risks": flags,
        "catalysts": deadline,
    }


def section_claim_ids(
    mapped: dict[str, list[Figure]], by_key: dict[str, Claim], section: str, prose: list[str]
) -> list[str]:
    """A section's claim ids: those its prose uses, then those of the digest parts it covers."""
    keys = [*prose, *(f.key for f in mapped.get(section, []))]
    return list(dict.fromkeys(by_key[k].id for k in keys if k in by_key))


def plain_reason_text(narrative: Narrative) -> str:
    """Why no section has prose: the sections' own reasons, in order, each said once."""
    if narrative.unreachable is not None:
        reasons = [narrative.unreachable]
    else:
        reasons = list(dict.fromkeys(s.plain_reason for s in narrative.sections if s.plain_reason))
    messages = [PLAIN_MESSAGES.get(r, r) for r in reasons] or ["No section has a narrative."]
    return " ".join(messages) + PLAIN_SUFFIX


def assemble(
    *,
    report_id: str,
    digest: Digest,
    claims: list[Claim],
    narrative: Narrative,
    created_at: datetime,
) -> ResearchReport:
    by_key = {c.key: c for c in claims}
    mapped = section_figures(digest)
    sections: list[ReportSection] = []
    for s in narrative.sections:
        ids = section_claim_ids(mapped, by_key, s.key, s.claim_keys)
        sections.append(ReportSection(key=s.key, title=s.title, text=s.text, claim_ids=ids))
    full = narrative.any_text
    return ResearchReport(
        id=report_id,
        ticker=digest.company.ticker,
        cik=digest.company.cik,
        build_id=digest.build_id,
        accessions=digest.accessions(),
        prompt_version=narrative.prompt_version if full else None,
        mode=ReportMode.FULL if full else ReportMode.PLAIN,
        plain_reason=None if full else plain_reason_text(narrative),
        sections=sections,
        claims=claims,
        grounding=narrative.grounding(),
        created_at=created_at,
    )


class StoredSection(BaseModel):
    """One section as stored in `narrative_json`: its text, call, cost and why it's empty."""

    model_config = ConfigDict(extra="forbid")

    key: str
    title: str
    text: str | None
    claim_keys: list[str]
    plain_reason: str | None
    message: str | None
    call_id: str | None
    model: str | None
    cost_usd: float
    cache_hit: bool
    grounding: GroundingResult | None


class StoredNarrative(BaseModel):
    model_config = ConfigDict(extra="forbid")

    prompt_version: str | None
    cost_usd: float
    unreachable: str | None
    sections: list[StoredSection]


def narrative_record(narrative: Narrative) -> StoredNarrative:
    """What's stored as `narrative_json`."""
    return StoredNarrative(
        prompt_version=narrative.prompt_version,
        cost_usd=narrative.cost_usd,
        unreachable=narrative.unreachable,
        sections=[
            StoredSection(
                key=s.key,
                title=s.title,
                text=s.text,
                claim_keys=s.claim_keys,
                plain_reason=s.plain_reason,
                message=s.message,
                call_id=s.call_id,
                model=s.model,
                cost_usd=s.cost_usd,
                cache_hit=s.cache_hit,
                grounding=s.grounding,
            )
            for s in narrative.sections
        ],
    )
