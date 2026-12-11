"""Guidance sentences in a press release, labelled by the fast model (WT-65 step 5).

The release's units (`release.units`: sentences and table rows, with offsets) go to the fast model
(Haiku 5.5, "Spark") through the WT-21 gateway, in one call per release. It returns the guidance
units, each with a quote and a label: raised, lowered, reaffirmed, issued or withdrawn. Units it
doesn't return are not guidance.

Grounding, as in WT-30's classifier: code looks for the quote inside the unit the model named.
Only wrapping quotation marks and whitespace at its ends are ignored; everything else must match
exactly. The span kept is the release's own text at the offsets found, so the quote is verbatim by
construction. A quote that isn't in its unit is dropped together with its label, and the run
lists it. The model never supplies a number: the label is a choice from a closed list, and the
quote is offsets into text that was already there (principle 10).

A label is a model's choice; the quote is the fact. Every item carries the model and the prompt
version that made its label.

What the call is part of is the caller's `Work` (WT-68's spend ladder): a person's `glint evidence`
is `requested` and never held back; a holding review passes its own kind. A label the ladder holds
back is the gateway's plain view with reason `spend_ladder`: the release stays unlabelled, with
that reason, and nothing is guessed. Given a `BatchRun` that hasn't been submitted, the call is
queued in it instead of asked (`queue_release`); the same call made after the batch has ended
takes the batch's answer and is grounded exactly as a live one.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from glint.contracts.enums import LlmSurface, ModelRole
from glint.evidence.config import GuidanceRules
from glint.evidence.models import GuidanceLabel
from glint.evidence.release import Unit
from glint.llm.batch import BatchRun
from glint.llm.client import Completion, Gateway
from glint.llm.ladder import Work
from glint.llm.prompts import Prompt, load_prompt

PROMPT_PATH = Path(__file__).parent / "prompts" / "evidence_guidance.md"
PURPOSE = "evidence_guidance"
REF_KIND = "press_release"

# Characters a model may wrap a quote in. Stripped from the ends only.
_WRAPPERS = " \t\n\"'“”‘’«»"


class GuidanceQuote(BaseModel):
    n: int = Field(description="The unit's number")
    quote: str = Field(description="The guidance text, copied character for character from it")
    label: GuidanceLabel = Field(description="raised, lowered, reaffirmed, issued or withdrawn")


class GuidanceAnswer(BaseModel):
    guidance: list[GuidanceQuote] = Field(description="Only the units that give guidance")


def load_guidance_prompt() -> Prompt:
    return load_prompt(PROMPT_PATH)


# How a unit is shown to the model. The gateway renders inputs as JSON, where a tab or a line
# break becomes a two-character escape ("\\t"): "34.0<tab>%" would then read as 34.0 in the
# inputs and as 34.0% in the model's quote, and grounding would call the figure invented. So a
# table cell break is shown as " | " and a line break as a space; a quote of the shown text maps
# back to exact offsets in the release (`shown_offsets`).
CELL_BREAK = " | "
_SHOWN = {"\t": CELL_BREAK, "\n": " ", "\r": " "}


def shown(text: str) -> tuple[str, list[int]]:
    """The text as the model sees it, and for each of its characters the offset in `text` it
    stands for (one more entry: the end)."""
    out: list[str] = []
    where: list[int] = []
    for i, ch in enumerate(text):
        rep = _SHOWN.get(ch, ch)
        out.append(rep)
        where.extend([i] * len(rep))
    where.append(len(text))
    return "".join(out), where


def locate(quote: str, text: str) -> tuple[int, int] | None:
    """Offsets of `quote` in `text`, or None. Only wrapping quotation marks and whitespace at the
    ends are ignored; everything else must match exactly. The first occurrence wins."""
    q = quote.strip(_WRAPPERS)
    if not q:
        return None
    start = text.find(q)
    if start < 0:
        return None
    return start, start + len(q)


@dataclass(frozen=True)
class LabelledSpan:
    unit: Unit
    start: int  # offsets in the release's text
    end: int
    label: GuidanceLabel


@dataclass(frozen=True)
class Labelling:
    """One release's outcome."""

    spans: list[LabelledSpan]
    dropped: list[str]  # why each dropped quote was dropped, with the quote
    units_sent: int
    units_cut: int
    ok: bool
    reason: str | None  # the gateway's plain reason when `ok` is False
    model: str
    prompt_version: str
    cost_usd: float
    cache_hit: bool


def sendable(units: Sequence[Unit], text: str, rules: GuidanceRules) -> tuple[list[Unit], int]:
    """The units sent (short enough, at most `max_units`) and how many were cut by the cap."""
    fit = [u for u in units if u.end - u.start <= rules.max_unit_chars]
    return fit[: rules.max_units], max(0, len(fit) - rules.max_units)


def unit_inputs(company: str, document: str, units: Sequence[Unit], text: str) -> dict[str, Any]:
    return {
        "company": company,
        "document": document,
        "units": [{"n": u.n, "text": shown(text[u.start : u.end])[0]} for u in units],
    }


def ground(
    answer: GuidanceAnswer, units: Sequence[Unit], text: str
) -> tuple[list[LabelledSpan], list[str]]:
    """Keep each quote found verbatim in the unit it names, as the unit was shown; drop the
    rest with the reason. A kept quote's offsets are in the release's own text."""
    by_n = {u.n: u for u in units}
    kept: list[LabelledSpan] = []
    dropped: list[str] = []
    seen: set[tuple[int, int]] = set()
    for g in answer.guidance:
        unit = by_n.get(g.n)
        if unit is None:
            dropped.append(f"unit {g.n} was not sent: {g.quote!r}")
            continue
        seen_text, where = shown(text[unit.start : unit.end])
        span = locate(g.quote, seen_text)
        if span is None:
            dropped.append(f"not verbatim in unit {g.n}: {g.quote!r}")
            continue
        start, end = unit.start + where[span[0]], unit.start + where[span[1] - 1] + 1
        while start < end and text[start].isspace():  # a quote cut inside a " | " cell break
            start += 1
        while end > start and text[end - 1].isspace():
            end -= 1
        if start == end:
            dropped.append(f"only a cell break in unit {g.n}: {g.quote!r}")
            continue
        if (start, end) in seen:
            continue
        seen.add((start, end))
        kept.append(LabelledSpan(unit, start, end, g.label))
    kept.sort(key=lambda s: s.start)
    return kept, dropped


def label_release(
    gateway: Gateway,
    *,
    company: str,
    document: str,
    text: str,
    units: Sequence[Unit],
    rules: GuidanceRules,
    prompt: Prompt | None = None,
    run_id: str | None = None,
    ref_id: str | None = None,
    work: Work = Work.REQUESTED,
) -> tuple[Labelling, Completion[GuidanceAnswer]]:
    """Label one release's guidance units. One gateway call (the gateway retries grounding once).

    `work` is what the call is part of, for the spend ladder; the default, a person's request, is
    never held back. A call held back comes back unlabelled with reason `spend_ladder`."""
    p = prompt or load_guidance_prompt()
    sent, cut = sendable(units, text, rules)
    result = gateway.complete(
        purpose=PURPOSE,
        prompt=p,
        inputs=unit_inputs(company, document, sent, text),
        schema=GuidanceAnswer,
        model_role=ModelRole.FAST,
        surface=LlmSurface.RESEARCH,
        run_id=run_id,
        ref_kind=REF_KIND,
        ref_id=ref_id,
        work=work,
    )
    if result.answer is None:
        reason = result.plain_reason.value if result.plain_reason else "no_answer"
        labelling = Labelling(
            [],
            [],
            len(sent),
            cut,
            False,
            reason,
            result.model,
            result.prompt_version,
            result.cost_usd,
            result.cache_hit,
        )
        return labelling, result
    spans, dropped = ground(result.answer, sent, text)
    labelling = Labelling(
        spans,
        dropped,
        len(sent),
        cut,
        True,
        None,
        result.model,
        result.prompt_version,
        result.cost_usd,
        result.cache_hit,
    )
    return labelling, result


def collecting(batch: BatchRun | None, work: Work) -> bool:
    """Whether a label call is queued in `batch` rather than asked: the batch hasn't been
    submitted yet, and the call may batch (not a person's request; `evidence_guidance` in
    `batch.purposes`). Once the batch is submitted the call is asked, and the gateway uses the
    batch's answer for it."""
    return batch is not None and batch.batch_id is None and batch.batchable(PURPOSE, work)


def queue_release(
    batch: BatchRun,
    *,
    company: str,
    document: str,
    text: str,
    units: Sequence[Unit],
    rules: GuidanceRules,
    work: Work,
    prompt: Prompt | None = None,
    ref_id: str | None = None,
) -> bool:
    """Queue the call `label_release` would make, unchanged, in `batch`. False: it won't batch
    (the answer cache holds it, or the ladder would hold it back); asked later, it is answered
    from the cache or held back with its reason, as a live call is."""
    sent, _ = sendable(units, text, rules)
    return batch.add(
        purpose=PURPOSE,
        prompt=prompt or load_guidance_prompt(),
        inputs=unit_inputs(company, document, sent, text),
        schema=GuidanceAnswer,
        model_role=ModelRole.FAST,
        surface=LlmSurface.RESEARCH,
        work=work,
        ref_kind=REF_KIND,
        ref_id=ref_id,
    )
