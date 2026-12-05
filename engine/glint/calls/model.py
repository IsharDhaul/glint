"""The transcript model (WT-28 step 1): a call in the shape a vendor delivers.

A transcript is `glint.contracts.calls.Call`: call details, participants (name, role, side) and
segments (section, speaker, text, order). Real transcripts later need one adapter into this shape
and nothing else (PLAN.md §4.6). This module adds what the contract can't say on its own: the
fictional id rules, the structural checks every stored call passes, and the question-and-answer
pairing that the stress features and WT-30's classifier read.
"""

import re
from dataclasses import dataclass

from glint.contracts.calls import FICTIONAL_ID_PREFIX, Call, CallSummary, Participant, Segment
from glint.contracts.enums import CallSection, ParticipantSide

COMPANY_ID_RE = re.compile(r"^fict-(\d{2})$")
CALL_ID_RE = re.compile(r"^fict-(\d{2})-(\d{4})q([1-4])$")
QUARTER_RE = re.compile(r"^(\d{4})Q([1-4])$")


class CallModelError(ValueError):
    """A transcript that breaks the model's rules (or the fiction rules, PLAN.md §4.6)."""


def is_fictional_id(value: str) -> bool:
    return value.startswith(FICTIONAL_ID_PREFIX)


def company_id(n: int) -> str:
    """`fict-01` … `fict-99`."""
    if not 1 <= n <= 99:
        raise CallModelError(f"fictional company number out of range: {n}")
    return f"{FICTIONAL_ID_PREFIX}{n:02d}"


def call_id(company: str, quarter: str) -> str:
    """`fict-03` + `2026Q3` → `fict-03-2026q3`."""
    if not COMPANY_ID_RE.match(company):
        raise CallModelError(f"not a fictional company id: {company!r}")
    m = QUARTER_RE.match(quarter)
    if m is None:
        raise CallModelError(f"not a quarter like 2026Q3: {quarter!r}")
    return f"{company}-{m.group(1)}q{m.group(2)}"


def parse_call_id(value: str) -> tuple[str, str]:
    """`fict-03-2026q3` → (`fict-03`, `2026Q3`). Anything else is refused."""
    m = CALL_ID_RE.match(value)
    if m is None:
        raise CallModelError(f"not a fictional call id like fict-03-2026q3: {value!r}")
    return f"{FICTIONAL_ID_PREFIX}{m.group(1)}", f"{m.group(2)}Q{m.group(3)}"


def quarter_key(quarter: str) -> tuple[int, int]:
    m = QUARTER_RE.match(quarter)
    if m is None:
        raise CallModelError(f"not a quarter like 2026Q3: {quarter!r}")
    return int(m.group(1)), int(m.group(2))


def sides(call: Call) -> dict[str, ParticipantSide]:
    return {p.name: p.side for p in call.participants}


def validate_call(call: Call) -> Call:
    """Every stored call passes these checks; the loader and the generator both run them."""
    if not COMPANY_ID_RE.match(call.company_id):
        raise CallModelError(f"company id must be fictional (fict-NN): {call.company_id!r}")
    if parse_call_id(call.id) != (call.company_id, call.quarter):
        raise CallModelError(f"call id {call.id!r} disagrees with {call.company_id} {call.quarter}")
    names = [p.name for p in call.participants]
    if len(set(names)) != len(names):
        raise CallModelError(f"{call.id}: duplicate participant names")
    if [s.order for s in call.segments] != list(range(len(call.segments))):
        raise CallModelError(f"{call.id}: segment orders must run 0, 1, 2, … in list order")
    known = set(names)
    for s in call.segments:
        if s.speaker not in known:
            raise CallModelError(f"{call.id}: segment {s.order} speaker {s.speaker!r} is unknown")
        if not s.text.strip():
            raise CallModelError(f"{call.id}: segment {s.order} is empty")
    sections = [s.section for s in call.segments]
    first_qa = sections.index(CallSection.QA) if CallSection.QA in sections else len(sections)
    if CallSection.PREPARED in sections[first_qa:]:
        raise CallModelError(f"{call.id}: prepared remarks after Q&A has started")
    return call


@dataclass(frozen=True)
class QaPair:
    """An analyst question and the management answer that follows it."""

    question: Segment
    answer: Segment


def qa_pairs(call: Call) -> list[QaPair]:
    """Each analyst segment in Q&A, paired with the next management segment before the next
    analyst or operator turn. A question nobody answers has no pair."""
    side = sides(call)
    qa = [s for s in call.segments if s.section is CallSection.QA]
    pairs: list[QaPair] = []
    for i, seg in enumerate(qa):
        if side[seg.speaker] is not ParticipantSide.ANALYST:
            continue
        for nxt in qa[i + 1 :]:
            nxt_side = side[nxt.speaker]
            if nxt_side is ParticipantSide.MANAGEMENT:
                pairs.append(QaPair(seg, nxt))
                break
            if nxt_side in (ParticipantSide.ANALYST, ParticipantSide.OPERATOR):
                break
    return pairs


def management_segments(call: Call, section: CallSection | None = None) -> list[Segment]:
    """Management's segments, in order; one section or both."""
    side = sides(call)
    return [
        s
        for s in call.segments
        if side[s.speaker] is ParticipantSide.MANAGEMENT
        and (section is None or s.section is section)
    ]


def participant(call: Call, name: str) -> Participant:
    for p in call.participants:
        if p.name == name:
            return p
    raise CallModelError(f"{call.id}: no participant {name!r}")


def summary(call: Call) -> CallSummary:
    """The call's details without participants and segments (`GET /api/calls`)."""
    return CallSummary.model_validate(call.model_dump(exclude={"participants", "segments"}))
