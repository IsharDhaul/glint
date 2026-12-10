"""The written pitch (WT-54 step 2): each argument in words, through the gateway on the fund
surface (a pitch takes a side, so verdicts are allowed).

Five sections get words: thesis, variant view, catalysts, risks and what would change our mind.
Valuation and sizing stay figures only: the valuation slide is the digest's own exhibits, and the
size is the limit checker's, never a model's (principle 11).

Every call reads the same context, the research digest's model view (`research.narrative`): only
displayed figures that are claims, provenance dates and verbatim quotes. So the five calls share
one cached prefix, and "grounded" already implies "every figure is the digest's". The inputs name
the section, the side and the figures on that section's slide, as the slide shows them.

After the gateway's grounding passes, every figure is checked again against the claims
(`claims.unresolved`), as the research narrative does. A section that fails either check, or that
can't reach the model, keeps its figures and no words: the plain view (principle 10), and the
reason is kept so the caller can say so, and stored on the section as its `note`.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from glint.contracts.enums import Direction, LlmSurface, ModelRole, PitchNoteCode
from glint.contracts.llm import GroundingResult
from glint.contracts.pitch import PitchNote, PitchSection
from glint.llm.client import Completion, Gateway
from glint.llm.grounding import TickerResolver
from glint.llm.prompts import Prompt, load_prompt
from glint.research.claims import unresolved
from glint.research.digest import Digest, Figure
from glint.research.narrative import PLAIN_MESSAGES, UNREACHABLE, model_view

PROMPT_PATH = Path(__file__).parent / "prompts" / "pitch_section.md"
PURPOSE = "pitch_section"
REF_KIND = "pitch"

WRITTEN: tuple[str, ...] = ("thesis", "variant_view", "catalysts", "risks", "change_our_mind")

MESSAGES: dict[str, str] = {
    **PLAIN_MESSAGES,
    "no_llm": "The words weren't requested (--no-llm).",
    "unresolved": "The model's words had a figure that resolves to no claim in the report.",
}

# The plain pitch (`make_pitch`: the API's, and `glint pitch --no-llm`): no section was asked for.
NOT_REQUESTED = PitchNote(
    code=PitchNoteCode.NOT_REQUESTED,
    message="The words weren't requested: this is the plain pitch, figures only.",
)


class PitchText(BaseModel):
    """One section's words. Every figure in them must come from the context."""

    text: str = Field(description="One paragraph of about 50 to 80 words")


def load_pitch_prompt() -> Prompt:
    return load_prompt(PROMPT_PATH)


def slide_view(figures: Sequence[Figure]) -> list[dict[str, Any]]:
    """The figures on one slide, as the slide shows them: label, displayed value, period."""
    out: list[dict[str, Any]] = []
    for f in figures:
        row: dict[str, Any] = {"label": f.label, "value": f.display}
        if f.period_end is not None:
            row["period"] = f.period_end.isoformat()
        out.append(row)
    return out


@dataclass
class SectionWords:
    key: str
    text: str | None
    plain_reason: str | None  # PlainReason value, "unresolved" or "no_llm"
    message: str | None
    grounding: GroundingResult | None = None
    call_id: str | None = None
    model: str | None = None
    cost_usd: float = 0.0
    cache_hit: bool = False

    @property
    def note(self) -> PitchNote | None:
        """Why the section has no words, as the pitch stores it; None when it has words."""
        if self.text is not None or self.plain_reason is None:
            return None
        if self.plain_reason == "no_llm":
            return PitchNote(code=PitchNoteCode.NOT_REQUESTED, message=MESSAGES["no_llm"])
        code = PitchNoteCode(self.plain_reason)
        return PitchNote(code=code, message=self.message or MESSAGES.get(code.value, code.value))


@dataclass
class Writing:
    sections: list[SectionWords]
    prompt_version: str | None  # set when any section reached the model (or the answer cache)
    cost_usd: float
    completions: list[Completion[PitchText]] = field(
        default_factory=list[Completion[PitchText]]
    )  # what the gateway returned, in order (for `glint llm record`)

    def text(self, key: str) -> str | None:
        return next((s.text for s in self.sections if s.key == key), None)

    def note(self, key: str) -> PitchNote | None:
        return next((s.note for s in self.sections if s.key == key), None)

    @property
    def empty(self) -> list[SectionWords]:
        """Sections the model was meant to write that have no words, with the reason."""
        return [s for s in self.sections if s.text is None]


def plain_writing(reason: str) -> Writing:
    """No words at all, for one stated reason (no key, --no-llm)."""
    return Writing(
        sections=[SectionWords(k, None, reason, MESSAGES.get(reason)) for k in WRITTEN],
        prompt_version=None,
        cost_usd=0.0,
    )


def write_sections(
    gateway: Gateway,
    digest: Digest,
    sections: Sequence[PitchSection],
    figures: dict[str, list[Figure]],
    direction: Direction,
    *,
    run_id: str,
    pitch_id: str,
    tickers: TickerResolver | None,
) -> Writing:
    """The words for each written section, in the pitch's order; the plain view for any that
    can't be written. Stops asking once the model can't be reached (no key, a budget spent)."""
    prompt = load_pitch_prompt()
    context = model_view(digest)
    out: list[SectionWords] = []
    completions: list[Completion[PitchText]] = []
    stopped: str | None = None
    for s in sections:
        if s.key not in WRITTEN:
            continue
        if stopped is not None:
            out.append(SectionWords(s.key, None, stopped, MESSAGES[stopped]))
            continue
        c = gateway.complete(
            purpose=PURPOSE,
            prompt=prompt,
            inputs={
                "section": s.key,
                "title": s.title,
                "side": direction.value,
                "on_this_slide": slide_view(figures.get(s.key, [])),
            },
            context=context,
            schema=PitchText,
            model_role=ModelRole.REASONING,
            surface=LlmSurface.FUND,
            tickers=tickers,
            run_id=run_id,
            ref_kind=REF_KIND,
            ref_id=pitch_id,
        )
        completions.append(c)
        w = SectionWords(
            key=s.key,
            text=None,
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
            w.plain_reason, w.message = c.plain_reason.value, MESSAGES[c.plain_reason]
            if c.plain_reason in UNREACHABLE:
                stopped = c.plain_reason.value
        elif bad := unresolved(c.answer.text, digest):
            w.plain_reason = "unresolved"
            w.message = f"{MESSAGES['unresolved']} ({', '.join(bad)})"
        else:
            w.text = c.answer.text
        out.append(w)
    reached = any(w.call_id is not None or w.cache_hit for w in out)
    return Writing(
        sections=out,
        prompt_version=prompt.version if reached else None,
        cost_usd=sum(w.cost_usd for w in out),
        completions=completions,
    )
