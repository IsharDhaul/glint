"""The question classifier (WT-30 step 1): labels, verbatim spans, the retry on a missed quote.

The model's answers here are scripted (a transport that hands back queued responses, never the
network). The replay tests over real recordings are in test_eval.py.
"""

import json
import re
from collections import deque
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from glint.calls.classifier import (
    NOT_VERBATIM,
    SPAN_FEATURE,
    ClassifierAnswer,
    classify_call,
    load_classifier_prompt,
    locate,
    non_answer_note,
    non_answer_rate,
)
from glint.calls.corpus import Corpus
from glint.calls.model import qa_pairs
from glint.contracts.calls import EvidenceSpan, QuestionLabel
from glint.contracts.enums import AnswerLabel, LlmMode
from glint.llm.client import Gateway
from glint.llm.config import GatewayConfig
from glint.llm.transport import RawResponse, Request, Usage
from glint.user.db import UserDatabase
from tests.conftest import make_settings

NOW = datetime(2026, 12, 5, 12, 0, tzinfo=UTC)


class Scripted:
    """A transport that answers from a queue, recording what it was sent. Never the network."""

    def __init__(self, answers: list[str]) -> None:
        self.answers = deque(answers)
        self.sent: list[Request] = []

    def send(self, request: Request) -> RawResponse:
        self.sent.append(request)
        text = self.answers.popleft()
        return RawResponse("claude-haiku-5-5", text, "end_turn", Usage(500, 40))


def answer_json(label: AnswerLabel, quote: str) -> str:
    return json.dumps({"label": label.value, "quote": quote})


def gateway(tmp_path: Path, transport: Scripted) -> Gateway:
    s = make_settings(
        db_dir=tmp_path / "data",
        raw_dir=tmp_path / "raw",
        llm_cache_dir=tmp_path / "llm-cache",
        llm_mode=LlmMode.REPLAY.value,
    )
    cfg = replace(GatewayConfig.resolve(s), api_key=None)
    db = UserDatabase(tmp_path / "data" / "user.sqlite")
    db.ensure()
    return Gateway(cfg, transport, db, clock=lambda: NOW)


# --- locate: the span is the answer's own text --------------------------------------------------


def test_locate_finds_exact_text() -> None:
    text = "Revenue grew. We don't break that out. Margins held."
    start, end = locate("We don't break that out.", text) or (0, 0)
    assert text[start:end] == "We don't break that out."


@pytest.mark.parametrize(
    "quote",
    [
        '"We don\'t break that out."',
        "“We don't break that out.”",
        "  We don't break that out.\n",
    ],
)
def test_locate_ignores_wrapping_quotes_and_space_only(quote: str) -> None:
    text = "Revenue grew. We don't break that out. Margins held."
    span = locate(quote, text)
    assert span is not None and text[span[0] : span[1]] == "We don't break that out."


@pytest.mark.parametrize(
    "quote",
    [
        "We do not break that out.",  # paraphrase
        "we don't break that out.",  # case changed
        "Revenue grew. … Margins held.",  # joined with an ellipsis
        "We don't  break that out.",  # spacing changed
        "",
        '""',
    ],
)
def test_locate_refuses_anything_not_verbatim(quote: str) -> None:
    assert locate(quote, "Revenue grew. We don't break that out. Margins held.") is None


@given(st.text(min_size=1, max_size=200), st.integers(0, 199), st.integers(1, 60))
def test_located_span_always_equals_the_text_at_its_offsets(text: str, at: int, n: int) -> None:
    quote = text[at % len(text) : at % len(text) + n]
    span = locate(quote, text)
    if span is not None:
        assert quote.strip(" \t\n\"'“”‘’«»") == text[span[0] : span[1]]


# --- classify_call: labels and spans ------------------------------------------------------------


def test_every_label_carries_a_verbatim_span_from_its_answer(
    tmp_path: Path, corpus: Corpus
) -> None:
    call = next(iter(corpus.calls.values()))
    pairs = qa_pairs(call)
    # The model quotes the first sentence of each answer and labels them in turn.
    labels = list(AnswerLabel)
    script = [
        answer_json(labels[i % 3], p.answer.text.split(". ")[0] + ".") for i, p in enumerate(pairs)
    ]
    result = classify_call(gateway(tmp_path, Scripted(script)), call)
    assert result.complete and len(result.labels) == len(pairs)
    segs = {s.order: s for s in call.segments}
    for pair, q in zip(pairs, result.labels, strict=True):
        assert q.question_order == pair.question.order and q.answer_order == pair.answer.order
        assert q.span.segment_order == pair.answer.order
        assert q.span.feature == SPAN_FEATURE
        assert segs[q.span.segment_order].text[q.span.start : q.span.end] == q.span.text
        assert q.span.text  # never empty


def test_a_missed_quote_is_sent_back_once_with_the_reason(tmp_path: Path, corpus: Corpus) -> None:
    call = next(iter(corpus.calls.values()))
    first = qa_pairs(call)[0]
    good = first.answer.text.split(". ")[0] + "."
    script = [
        answer_json(AnswerLabel.DEFLECTED, "Something nobody said."),
        answer_json(AnswerLabel.DEFLECTED, good),
    ]
    script += [
        answer_json(AnswerLabel.ANSWERED, p.answer.text.split(". ")[0] + ".")
        for p in qa_pairs(call)[1:]
    ]
    t = Scripted(script)
    result = classify_call(gateway(tmp_path, t), call)
    assert result.pairs[0].calls == 2 and result.pairs[0].label is not None
    assert result.pairs[0].label.span.text == good
    retry = t.sent[1]["messages"][0]["content"][-1]["text"]
    assert "Something nobody said." in retry and "previous_quote_not_found" in retry


def test_two_missed_quotes_leave_the_pair_unclassified(tmp_path: Path, corpus: Corpus) -> None:
    call = next(iter(corpus.calls.values()))
    rest = [
        answer_json(AnswerLabel.ANSWERED, p.answer.text.split(". ")[0] + ".")
        for p in qa_pairs(call)[1:]
    ]
    script = [
        answer_json(AnswerLabel.DEFLECTED, "Invented one."),
        answer_json(AnswerLabel.DEFLECTED, "Invented two."),
        *rest,
    ]
    result = classify_call(gateway(tmp_path, Scripted(script)), call)
    assert result.pairs[0].label is None and result.pairs[0].reason == NOT_VERBATIM
    assert not result.complete
    assert result.non_answer_rate is None  # never a rate over the questions that came back


def test_without_a_model_every_pair_is_unclassified_and_says_why(
    tmp_path: Path, corpus: Corpus
) -> None:
    call = next(iter(corpus.calls.values()))
    gw = gateway(tmp_path, Scripted([]))
    gw.transport = None  # live mode without a key
    result = classify_call(gw, call)
    assert result.labels == [] and {p.reason for p in result.pairs} == {"no_api_key"}
    assert result.non_answer_rate is None and result.cost_usd == 0


def test_concurrent_classification_keeps_the_calls_order(tmp_path: Path, corpus: Corpus) -> None:
    call = next(iter(corpus.calls.values()))
    pairs = qa_pairs(call)
    # Every answer gets the same quote rule, so the order of sends doesn't change any answer.
    answers = {p.answer.text: p.answer.text.split(". ")[0] + "." for p in pairs}

    class ByAnswer(Scripted):
        def send(self, request: Request) -> RawResponse:
            body = request["messages"][0]["content"][-1]["text"]
            inputs = json.loads(body.split("\n", 1)[1].rsplit("\n", 1)[0])
            quote = answers[inputs["answer"]]
            return RawResponse(
                "claude-haiku-5-5",
                answer_json(AnswerLabel.ANSWERED, quote),
                "end_turn",
                Usage(500, 40),
            )

    result = classify_call(gateway(tmp_path, ByAnswer([])), call, workers=4)
    assert [p.question_order for p in result.pairs] == [p.question.order for p in pairs]


# --- the non-answer rate ------------------------------------------------------------------------


def _label(i: int, label: AnswerLabel) -> QuestionLabel:
    span = EvidenceSpan(segment_order=i + 1, start=0, end=1, text="W", feature=SPAN_FEATURE)
    return QuestionLabel(question_order=i, answer_order=i + 1, label=label, span=span)


def test_non_answer_rate_is_deflected_over_all_questions() -> None:
    labels = [
        _label(0, AnswerLabel.DEFLECTED),
        _label(1, AnswerLabel.PARTLY_ANSWERED),
        _label(2, AnswerLabel.ANSWERED),
        _label(3, AnswerLabel.ANSWERED),
    ]
    assert non_answer_rate(labels, 4) == 0.25


def test_non_answer_rate_is_null_when_any_question_is_missing_or_none_were_asked() -> None:
    assert non_answer_rate([_label(0, AnswerLabel.DEFLECTED)], 2) is None
    assert non_answer_rate([], 0) is None


def test_the_prompt_is_versioned_and_carries_the_grounding_rules() -> None:
    p = load_classifier_prompt()
    assert p.name == "call_classifier" and re.fullmatch(r"\d+\+rules\.\d+", p.version)
    assert "character for character" in p.system


def test_the_answer_schema_is_a_closed_label_list() -> None:
    with pytest.raises(ValueError):
        ClassifierAnswer.model_validate({"label": "evasive", "quote": "x"})


def test_non_answer_note_says_why_the_rate_is_null() -> None:
    span = EvidenceSpan(segment_order=1, start=0, end=1, text="x", feature="non_answer")
    one = QuestionLabel(question_order=0, answer_order=1, label=AnswerLabel.ANSWERED, span=span)
    assert non_answer_note(None, 3) is not None
    assert non_answer_note(None, 3).code == "NOT_CLASSIFIED"  # type: ignore[union-attr]
    assert non_answer_note([], 0).code == "NO_QUESTIONS"  # type: ignore[union-attr]
    assert non_answer_note([one], 2).code == "PARTIAL_LABELS"  # type: ignore[union-attr]
    assert non_answer_note([one], 1) is None and non_answer_rate([one], 1) == 0.0
