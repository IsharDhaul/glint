"""The question classifier (WT-30): is each analyst question answered, partly answered or deflected?

For every question-and-answer pair (`model.qa_pairs`), the fast model (PLAN.md §4.5, through the
WT-21 gateway) returns a label and a quote. Code then finds the quote in the answer's text; the
span stored is `answer.text[start:end]`, so it is verbatim by construction. A quote that isn't
in the answer is sent back once with that reason (as a new input, so the answer cache can't hand
back the same quote); a second miss leaves the pair unclassified, with the reason. The model never
supplies a number: the label is a choice from a closed list and the span is offsets into text that
was already there (principle 10).

The non-answer rate is the share of a call's questions labelled `deflected`. It is null unless
every question on the call was classified: a rate over the questions that happened to come back
would be an estimate (principle 3). Partly answered questions are not counted as non-answers: the
label keeps them visible on their own.

A reading aid only, like the rest of the stress read: agents never see it (`agent_visible: false`,
PLAN.md D9) until a study on real transcripts says it predicts something
(docs/research/stress-validation.md).
"""

import hashlib
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

import orjson
from pydantic import BaseModel, ConfigDict, Field

from glint.calls.model import QaPair, qa_pairs
from glint.contracts.api import CellNote
from glint.contracts.calls import Call, EvidenceSpan, QuestionLabel
from glint.contracts.enums import AnswerLabel, LlmSurface, ModelRole, NoteCode
from glint.llm.client import Completion, Gateway
from glint.llm.prompts import Prompt, load_prompt

PROMPT_PATH = Path(__file__).parent / "prompts" / "call_classifier.md"
PURPOSE = "call_classifier"
SPAN_FEATURE = "question_label"
"""`EvidenceSpan.feature` for a classifier quote, beside the lexicon features' spans."""

NOT_VERBATIM = "quote_not_verbatim"
"""Why a pair is unclassified when the model's quote wasn't found in the answer, twice."""

# Characters a model may wrap a quote in. Stripped from the ends only; the span stored is always
# the answer's own text at the offsets found.
_WRAPPERS = " \t\n\"'“”‘’«»"


class ClassifierAnswer(BaseModel):
    """What the model returns for one question."""

    label: AnswerLabel = Field(description="answered, partly_answered or deflected")
    quote: str = Field(
        description="One continuous passage copied character for character from the answer"
    )


def load_classifier_prompt() -> Prompt:
    return load_prompt(PROMPT_PATH)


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
class PairResult:
    """One question's outcome: a label with its span, or the reason there isn't one."""

    question_order: int
    answer_order: int
    label: QuestionLabel | None
    reason: str | None  # a PlainReason value or NOT_VERBATIM when label is None
    cost_usd: float
    calls: int  # gateway calls made (1, or 2 after a quote that wasn't verbatim)
    cache_hits: int
    model: str
    prompt_version: str


@dataclass(frozen=True)
class CallClassification:
    call_id: str
    pairs: list[PairResult]

    @property
    def labels(self) -> list[QuestionLabel]:
        return [p.label for p in self.pairs if p.label is not None]

    @property
    def complete(self) -> bool:
        return bool(self.pairs) and all(p.label is not None for p in self.pairs)

    @property
    def cost_usd(self) -> float:
        return sum(p.cost_usd for p in self.pairs)

    @property
    def non_answer_rate(self) -> float | None:
        return non_answer_rate(self.labels, len(self.pairs))


def non_answer_rate(labels: Sequence[QuestionLabel], questions: int) -> float | None:
    """Deflected questions over all questions; None unless every question has a label (or there
    are no questions)."""
    if questions == 0 or len(labels) != questions:
        return None
    return sum(1 for q in labels if q.label is AnswerLabel.DEFLECTED) / questions


def non_answer_note(labels: Sequence[QuestionLabel] | None, questions: int) -> CellNote | None:
    """Why `non_answer_rate` is null; None when it has a value. `labels` None: never classified."""
    if labels is None:
        return CellNote(
            code=NoteCode.NOT_CLASSIFIED,
            message="No saved question labels for this call: run `glint calls eval`",
        )
    if questions == 0:
        return CellNote(
            code=NoteCode.NO_QUESTIONS, message="The call has no analyst questions to answer"
        )
    if len(labels) != questions:
        return CellNote(
            code=NoteCode.PARTIAL_LABELS,
            message=f"{len(labels)} of {questions} questions have a label; the rate needs all",
        )
    return None


def pair_inputs(question: str, answer: str, missed_quote: str | None = None) -> dict[str, Any]:
    """The model's inputs for one pair. `missed_quote`: the earlier quote that wasn't verbatim."""
    inputs: dict[str, Any] = {"question": question, "answer": answer}
    if missed_quote is not None:
        inputs["previous_quote_not_found"] = missed_quote
        inputs["note"] = (
            "Your previous quote does not appear in the answer exactly as written. "
            "Copy the quote character for character from the answer."
        )
    return inputs


def classify_text(
    gateway: Gateway,
    question: str,
    answer: str,
    *,
    prompt: Prompt,
    run_id: str | None = None,
    ref_id: str | None = None,
) -> tuple[ClassifierAnswer | None, tuple[int, int] | None, str | None, list[Completion[Any]]]:
    """Classify one question and answer: (answer, span offsets, reason if none, completions)."""
    done: list[Completion[Any]] = []
    missed: str | None = None
    for _ in range(2):
        result = gateway.complete(
            purpose=PURPOSE,
            prompt=prompt,
            inputs=pair_inputs(question, answer, missed),
            schema=ClassifierAnswer,
            model_role=ModelRole.FAST,
            surface=LlmSurface.RESEARCH,
            run_id=run_id,
            ref_kind="call_question",
            ref_id=ref_id,
        )
        done.append(result)
        if result.answer is None:
            reason = result.plain_reason.value if result.plain_reason else "no_answer"
            return None, None, reason, done
        span = locate(result.answer.quote, answer)
        if span is not None:
            return result.answer, span, None, done
        missed = result.answer.quote
    return None, None, NOT_VERBATIM, done


def classify_pair(
    gateway: Gateway, pair: QaPair, *, prompt: Prompt, call_id: str, run_id: str | None = None
) -> PairResult:
    q, a = pair.question, pair.answer
    answer, span, reason, done = classify_text(
        gateway, q.text, a.text, prompt=prompt, run_id=run_id, ref_id=f"{call_id}#{q.order}"
    )
    label: QuestionLabel | None = None
    if answer is not None and span is not None:
        start, end = span
        label = QuestionLabel(
            question_order=q.order,
            answer_order=a.order,
            label=answer.label,
            span=EvidenceSpan(
                segment_order=a.order,
                start=start,
                end=end,
                text=a.text[start:end],
                feature=SPAN_FEATURE,
            ),
        )
    return PairResult(
        question_order=q.order,
        answer_order=a.order,
        label=label,
        reason=reason,
        cost_usd=sum(c.cost_usd for c in done),
        calls=len(done),
        cache_hits=sum(1 for c in done if c.cache_hit),
        model=done[-1].model,
        prompt_version=done[-1].prompt_version,
    )


def classify_call(
    gateway: Gateway,
    call: Call,
    *,
    prompt: Prompt | None = None,
    run_id: str | None = None,
    workers: int = 1,
    on_pair: Callable[[PairResult], None] | None = None,
) -> CallClassification:
    """Every question on the call, in order. `workers` > 1 sends pairs concurrently (the gateway
    is thread-safe); results keep the call's order either way."""
    p = prompt or load_classifier_prompt()
    pairs = qa_pairs(call)

    def one(pair: QaPair) -> PairResult:
        r = classify_pair(gateway, pair, prompt=p, call_id=call.id, run_id=run_id)
        if on_pair is not None:
            on_pair(r)
        return r

    if workers <= 1:
        results = [one(pair) for pair in pairs]
    else:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            results = list(pool.map(one, pairs))
    return CallClassification(call_id=call.id, pairs=results)


# --- saved labels (step 2: the non-answer rate joins the stress read) ---------------------------
#
# Classifying costs money, so a stress read never calls the model. `glint calls eval` saves each
# call's labels beside the corpus, in `<raw>/calls/classified/<call_id>.json`; the read uses them
# when they were made from exactly this transcript (its SHA-256), and otherwise shows no rate.

CLASSIFIED_DIRNAME = "classified"


class Unclassified(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    question_order: int
    answer_order: int
    reason: str


class SavedClassification(BaseModel):
    """One call's labels as saved: what the stress read needs, and what made them."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    call_id: str
    transcript_sha256: str = Field(description="Of the call the labels were made from")
    model: str
    prompt_version: str
    question_count: int
    questions: list[QuestionLabel]
    unclassified: list[Unclassified]
    fictional: Literal[True] = True

    @property
    def non_answer_rate(self) -> float | None:
        return non_answer_rate(self.questions, self.question_count)


def classified_dir(corpus_folder: Path) -> Path:
    """Beside the corpus folder: `<raw>/calls/fictional` → `<raw>/calls/classified`."""
    return corpus_folder.parent / CLASSIFIED_DIRNAME


def transcript_sha256(call: Call) -> str:
    data = call.model_dump(mode="json")
    return hashlib.sha256(orjson.dumps(data, option=orjson.OPT_SORT_KEYS)).hexdigest()


def saved_from(call: Call, result: CallClassification) -> SavedClassification:
    if result.call_id != call.id:
        raise ValueError(f"labels for {result.call_id} can't be saved as {call.id}")
    first = result.pairs[0] if result.pairs else None
    return SavedClassification(
        call_id=call.id,
        transcript_sha256=transcript_sha256(call),
        model=first.model if first else "",
        prompt_version=first.prompt_version if first else "",
        question_count=len(result.pairs),
        questions=result.labels,
        unclassified=[
            Unclassified(
                question_order=p.question_order,
                answer_order=p.answer_order,
                reason=p.reason or "no_answer",
            )
            for p in result.pairs
            if p.label is None
        ],
    )


def save_classification(folder: Path, saved: SavedClassification) -> Path:
    """Write one call's labels atomically (temp file, then rename)."""
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{saved.call_id}.json"
    tmp = path.with_name(path.name + ".tmp")
    data = saved.model_dump(mode="json")
    tmp.write_bytes(orjson.dumps(data, option=orjson.OPT_SORT_KEYS | orjson.OPT_INDENT_2) + b"\n")
    tmp.replace(path)
    return path


def load_classification(folder: Path, call: Call) -> SavedClassification | None:
    """The call's saved labels, or None: none saved, unreadable, or made from another transcript
    (a corpus regenerated with another seed keeps its ids, not its text)."""
    path = folder / f"{call.id}.json"
    try:
        saved = SavedClassification.model_validate_json(path.read_bytes())
    except (OSError, ValueError):
        return None
    if saved.call_id != call.id or saved.transcript_sha256 != transcript_sha256(call):
        return None
    if saved.question_count != len(qa_pairs(call)):
        return None
    return saved
