"""The narrative (WT-29 step 3): one section at a time through the gateway, on the research surface.

Every section uses the same prompt (`prompts/research_section.md`) and the same context, the
digest's model view, so the gateway's cache breakpoint at the end of the context is reused: the
first section writes the cache and the other seven read it. The inputs name the section.

The model view is the digest as the model reads it: displayed values (never raw floats, so the
model copies the page's characters), ISO dates, verbatim quotes, and build text only where it
holds no figures. Build text with figures in it (a peer rule's band, a flag question's threshold)
is left out of the view, because those figures aren't claims and a model restating them would
make an unsourced number. The page still shows that text.

After the gateway's grounding passes, every figure in the section is checked again against the
claims (`claims.unresolved`). A section that fails is shown without a narrative and says why; it
shouldn't happen, because the view holds only claim displays, provenance dates and quotes.

When a call can't reach the model at all (no key, a budget spent, an unpriced model), the rest of
the sections aren't asked: the reason is the same for all of them.
"""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from glint.contracts.enums import LlmSurface, ModelRole
from glint.contracts.llm import GroundingResult
from glint.llm.client import Completion, Gateway, PlainReason
from glint.llm.grounding import TickerResolver
from glint.llm.grounding import figures as read_figures
from glint.llm.prompts import Prompt, load_prompt
from glint.research.claims import linked, unresolved
from glint.research.digest import Digest, Figure

PROMPT_PATH = Path(__file__).parent / "prompts" / "research_section.md"
PURPOSE = "research_section"

SECTIONS: tuple[tuple[str, str], ...] = (
    ("business", "Business"),
    ("industry", "Industry and peers"),
    ("numbers", "The numbers"),
    ("valuation", "Valuation"),
    ("bull", "Bull case"),
    ("bear", "Bear case"),
    ("risks", "Key risks"),
    ("catalysts", "Catalysts"),
)

# Reasons that mean the next section won't reach the model either: stop asking after the first.
# A model error is taken as an outage (retrying seven more sections only repeats it); a refusal
# or a grounding failure is about one section's text, so the next section is still asked.
UNREACHABLE = frozenset(
    {
        PlainReason.NO_API_KEY,
        PlainReason.MONTHLY_BUDGET,
        PlainReason.RUN_BUDGET,
        PlainReason.UNPRICED,
        PlainReason.MODEL_ERROR,
    }
)

PLAIN_MESSAGES: dict[str, str] = {
    PlainReason.NO_API_KEY: "No ANTHROPIC_API_KEY is set, so the model is off.",
    PlainReason.MONTHLY_BUDGET: "This month's model budget is spent.",
    PlainReason.RUN_BUDGET: "This run's model budget is spent.",
    PlainReason.UNPRICED: "The configured model has no price in config/llm.yaml.",
    PlainReason.REFUSAL: "The model declined to write this section.",
    PlainReason.MODEL_ERROR: "The model call failed.",
    PlainReason.GROUNDING_FAILED: "The model's text failed Glint's grounding check twice.",
    PlainReason.SPEND_LADDER: "Held back: this month's spend is near the cap.",
    "no_llm": "The narrative wasn't requested (--no-llm).",
    "unresolved": "The model's text had a figure that resolves to no claim.",
}


class SectionText(BaseModel):
    """One section's answer: prose only. Every figure in it must come from the context."""

    text: str = Field(description="Two short paragraphs, then one or two questions")


def load_section_prompt() -> Prompt:
    return load_prompt(PROMPT_PATH)


# --- The model view --------------------------------------------------------------------------


def numberless(text: str | None) -> str | None:
    """Build text the model may read: only if it holds no figures (they wouldn't be claims)."""
    if not text:
        return None
    return None if read_figures(text) else text


def _fig(f: Figure) -> dict[str, Any]:
    out: dict[str, Any] = {"label": f.label, "value": f.display}
    if f.basis is not None:
        out["basis"] = f.basis.value
    if f.period_end is not None:
        out["period"] = f.period_end.isoformat()
    if f.note is not None:
        out["note"] = f.note.code.value
        if (msg := numberless(f.note.message)) is not None:
            out["note_detail"] = msg
    if f.choice:
        out["chosen"] = "a configured default assumption: a choice, not a fact"
    return out


def model_view(d: Digest) -> dict[str, Any]:
    """The digest as the model reads it (the cached context of every section call)."""
    c = d.company
    view: dict[str, Any] = {
        "company": {
            "ticker": c.ticker,
            "name": c.display_name or c.name,
            "sector": c.sector,
            "industry": c.sic_description,
            "exchange": c.exchange,
            "filer_category": numberless(c.filer_category),
            "foreign_filer": c.is_foreign_filer,
            "reit": c.is_reit,
        },
        "as_of": {
            "fundamentals": d.as_of_fundamentals.date().isoformat()
            if d.as_of_fundamentals
            else None,
            "prices": d.as_of_prices.isoformat() if d.as_of_prices else None,
        },
        "key_figures": {g.key: [_fig(f) for f in g.figures] for g in d.key_figures},
        "history": {
            s.label: [
                {
                    "fiscal_year_end": p.period_end.isoformat() if p.period_end else None,
                    "value": p.display,
                }
                for p in s.points
            ]
            for s in d.history
        },
        "flags": [
            {
                "flag": fl.flag_id,
                "severity": fl.severity,
                **({"question": q} if (q := numberless(fl.question)) else {}),
                "evidence": [_fig(e) for e in fl.evidence],
            }
            for fl in d.flags
        ],
    }
    v = d.valuation
    if v.comps is not None:
        view["comparable_companies"] = {
            "peer_rule": "same Glint sector and SIC industry group, within a market-cap band"
            if v.comps.fallback is None
            else "the whole sector within a market-cap band (too few companies of the same "
            "industry group fell within the band)",
            "peers": [{"ticker": p.ticker, "name": p.display_name} for p in v.comps.peers],
            "metrics": {g.key: [_fig(f) for f in g.figures] for g in v.comps.metrics},
        }
    else:
        view["comparable_companies"] = {"missing": numberless(v.comps_null_reason) or "missing"}
    if v.dcf is not None:
        view["discounted_cash_flow"] = {
            "assumptions": [_fig(f) for f in v.dcf.assumptions],
            "result": [_fig(f) for f in v.dcf.result],
            "inputs": [_fig(f) for f in v.dcf.inputs],
        }
    else:
        view["discounted_cash_flow"] = {"missing": numberless(v.dcf_null_reason) or "missing"}
    f = d.filing
    if f is not None:
        view["filing"] = {
            "form": f.form,
            "filed": f.filed.isoformat(),
            "period": f.report_date.isoformat() if f.report_date else None,
            "business_one_liner": f.one_liner.text if f.one_liner else None,
            "risk_factor_headings": [q.text for q in f.risk_headings],
            "risk_factor_headings_note": "excerpts in the filing's order, not necessarily its "
            "full list: don't count them as the filing's total",
            "customers_at_ten_percent_or_more": None
            if f.customers is None
            else [
                {"sentence": cu.sentence.text, "shares": [_fig(p) for p in cu.percents]}
                for cu in f.customers
            ],
        }
    else:
        view["filing"] = {"missing": numberless(d.filing_null_reason) or "not available"}
    cat = d.catalysts
    next_filing: dict[str, Any] | None = None
    if cat.next_filing is not None and cat.next_filing.period_end is not None:
        form = "10-K" if "10-K" in (cat.next_filing_text or "") else "10-Q"
        next_filing = {
            "form": form,
            "deadline": cat.next_filing.period_end.isoformat(),
            "days_from_fundamentals_date": cat.next_filing.display,
            "rule": "SEC filing deadline for the company's filer category",
        }
    view["catalysts"] = {
        "next_sec_filing": next_filing
        or {"missing": numberless(cat.next_filing_null_reason) or "not worked out"},
        "dated_items_from_filing": [
            {"sentence": e.sentence.text, "date": e.date_text} for e in cat.expiries
        ],
    }
    return view


# --- Writing the sections ----------------------------------------------------------------------


@dataclass
class SectionResult:
    key: str
    title: str
    text: str | None
    claim_keys: list[str]
    plain_reason: str | None  # PlainReason value, "unresolved" or "no_llm"
    message: str | None
    grounding: GroundingResult | None
    call_id: str | None = None
    model: str | None = None
    cost_usd: float = 0.0
    cache_hit: bool = False


@dataclass
class Narrative:
    sections: list[SectionResult]
    prompt_version: str | None
    cost_usd: float
    unreachable: str | None = None  # a reason no section reached the model
    completions: list[Completion[SectionText]] = field(
        default_factory=list[Completion[SectionText]]
    )  # what the gateway returned, in order (for `glint llm record`)

    @property
    def any_text(self) -> bool:
        return any(s.text is not None for s in self.sections)

    def grounding(self) -> GroundingResult | None:
        """One result for the report: passed only if every section has text; the reasons name
        each empty section and why (a refusal, a budget, a grounding failure). None when no
        section reached the model at all (the plain report's `plain_reason` says why)."""
        if not any(s.grounding is not None or s.cache_hit for s in self.sections):
            return None
        reasons = [
            f"{s.key}: {r}"
            for s in self.sections
            for r in (s.grounding.reasons if s.grounding else [])
        ]
        reasons += [f"{s.key}: {s.message}" for s in self.sections if s.text is None and s.message]
        attempts = [s.grounding.attempts for s in self.sections if s.grounding is not None]
        empty = any(s.text is None for s in self.sections)
        return GroundingResult(
            passed=not empty,
            attempts=max(attempts, default=1),
            reasons=list(dict.fromkeys(reasons)),
            fallback=empty,
        )


def plain_narrative(reason: str) -> Narrative:
    """No narrative at all: every section empty, for one stated reason."""
    return Narrative(
        sections=[
            SectionResult(key, title, None, [], reason, PLAIN_MESSAGES.get(reason), None)
            for key, title in SECTIONS
        ],
        prompt_version=None,
        cost_usd=0.0,
        unreachable=reason,
    )


def write_narrative(
    gateway: Gateway,
    digest: Digest,
    *,
    run_id: str,
    report_id: str,
    tickers: TickerResolver | None,
) -> Narrative:
    """Each section in order, through the gateway; the plain view for any that can't be written."""
    prompt = load_section_prompt()
    context = model_view(digest)
    out: list[SectionResult] = []
    completions: list[Completion[SectionText]] = []
    stopped: str | None = None
    for key, title in SECTIONS:
        if stopped is not None:
            out.append(SectionResult(key, title, None, [], stopped, PLAIN_MESSAGES[stopped], None))
            continue
        c = gateway.complete(
            purpose=PURPOSE,
            prompt=prompt,
            inputs={"section": key, "title": title},
            context=context,
            schema=SectionText,
            model_role=ModelRole.REASONING,
            surface=LlmSurface.RESEARCH,
            tickers=tickers,
            run_id=run_id,
            ref_kind="research_report",
            ref_id=report_id,
        )
        completions.append(c)
        r = SectionResult(
            key=key,
            title=title,
            text=None,
            claim_keys=[],
            plain_reason=None,
            message=None,
            grounding=c.grounding,
            call_id=c.call_id,
            model=c.model,
            cost_usd=c.cost_usd,
            cache_hit=c.cache_hit,
        )
        if c.answer is None:
            assert c.plain_reason is not None
            r.plain_reason = c.plain_reason.value
            r.message = PLAIN_MESSAGES[c.plain_reason]
            if c.plain_reason in UNREACHABLE:
                stopped = c.plain_reason.value
        else:
            bad = unresolved(c.answer.text, digest)
            if bad:
                r.plain_reason, r.message = (
                    "unresolved",
                    (f"{PLAIN_MESSAGES['unresolved']} ({', '.join(bad)})"),
                )
            else:
                r.text = c.answer.text
                r.claim_keys = linked(c.answer.text, digest)
        out.append(r)
    reached = [s for s in out if s.call_id is not None or s.cache_hit]
    return Narrative(
        sections=out,
        prompt_version=prompt.version if reached else None,
        cost_usd=sum(s.cost_usd for s in out),
        unreachable=stopped if not reached else None,
        completions=completions,
    )
