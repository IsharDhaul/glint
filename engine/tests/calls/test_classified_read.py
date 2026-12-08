"""The non-answer rate joins the stress read (WT-30 step 2).

Labels are saved per call beside the corpus; the read, `glint calls read` and the API use them
only when they were made from the same transcript, and never call a model. The labels here are
built from the generator's planted truth (test data, no model).
"""

from pathlib import Path

import pytest
from typer.testing import CliRunner

import glint.calls.cli
from glint.calls import corpus as corpus_io
from glint.calls.classifier import (
    SPAN_FEATURE,
    CallClassification,
    PairResult,
    SavedClassification,
    classified_dir,
    load_classification,
    save_classification,
    saved_from,
    transcript_sha256,
)
from glint.calls.corpus import Corpus
from glint.calls.model import qa_pairs
from glint.calls.read import default_detector, stress_read
from glint.cli import app
from glint.contracts.calls import Call, EvidenceSpan, QuestionLabel
from glint.contracts.enums import AnswerLabel

runner = CliRunner()
STRESSED = "fict-02-2026q3"  # seed 7: the stressed quarter of fict-02


@pytest.fixture(autouse=True)
def _no_logging_setup(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(glint.calls.cli, "configure_logging", lambda: None)


def truth_classification(
    corpus: Corpus, call_id: str, drop: int | None = None
) -> CallClassification:
    """The planted labels as if the classifier had returned them, each quoting the answer's first
    sentence. `drop`: leave that question unclassified."""
    call, truth = corpus.calls[call_id], corpus.labels[call_id]
    by_q = {t.question_order: t.label for t in truth.questions}
    pairs: list[PairResult] = []
    for p in qa_pairs(call):
        text = p.answer.text
        end = text.index(".") + 1
        label = None
        if p.question.order != drop:
            label = QuestionLabel(
                question_order=p.question.order,
                answer_order=p.answer.order,
                label=by_q[p.question.order],
                span=EvidenceSpan(
                    segment_order=p.answer.order,
                    start=0,
                    end=end,
                    text=text[:end],
                    feature=SPAN_FEATURE,
                ),
            )
        pairs.append(
            PairResult(
                question_order=p.question.order,
                answer_order=p.answer.order,
                label=label,
                reason=None if label else "quote_not_verbatim",
                cost_usd=0.0,
                calls=1,
                cache_hits=0,
                model="claude-haiku-5-5",
                prompt_version="1+rules.2",
            )
        )
    return CallClassification(call_id=call_id, pairs=pairs)


def saved(corpus: Corpus, call_id: str, drop: int | None = None) -> SavedClassification:
    return saved_from(corpus.calls[call_id], truth_classification(corpus, call_id, drop))


def expected_rate(corpus: Corpus, call_id: str) -> float:
    qs = corpus.labels[call_id].questions
    return sum(1 for t in qs if t.label is AnswerLabel.DEFLECTED) / len(qs)


# --- saving and loading -------------------------------------------------------------------------


def test_saved_labels_round_trip(tmp_path: Path, corpus: Corpus) -> None:
    s = saved(corpus, STRESSED)
    save_classification(tmp_path, s)
    loaded = load_classification(tmp_path, corpus.calls[STRESSED])
    assert loaded is not None and loaded == s and loaded.fictional is True
    assert loaded.non_answer_rate == expected_rate(corpus, STRESSED)


def test_labels_for_another_transcript_never_attach(tmp_path: Path, corpus: Corpus) -> None:
    save_classification(tmp_path, saved(corpus, STRESSED))
    call = corpus.calls[STRESSED]
    segs = list(call.segments)
    segs[-1] = segs[-1].model_copy(update={"text": segs[-1].text + " Thank you."})
    edited = call.model_copy(update={"segments": segs})
    assert transcript_sha256(edited) != transcript_sha256(call)
    assert load_classification(tmp_path, edited) is None


def test_missing_or_damaged_labels_are_none(tmp_path: Path, corpus: Corpus) -> None:
    call = corpus.calls[STRESSED]
    assert load_classification(tmp_path, call) is None
    (tmp_path / f"{STRESSED}.json").write_text("{not json")
    assert load_classification(tmp_path, call) is None


def test_saving_under_the_wrong_call_is_refused(corpus: Corpus) -> None:
    other: Call = corpus.calls["fict-03-2026q3"]
    with pytest.raises(ValueError, match="can't be saved"):
        saved_from(other, truth_classification(corpus, STRESSED))


# --- the read -----------------------------------------------------------------------------------


def test_the_read_carries_questions_and_the_rate(corpus: Corpus) -> None:
    call = corpus.calls[STRESSED]
    read = stress_read(
        call, corpus.company_calls("fict-02"), default_detector(), saved(corpus, STRESSED)
    )
    assert read.non_answer_rate is not None and read.non_answer_rate > 0
    assert read.non_answer_rate == expected_rate(corpus, STRESSED)
    assert read.non_answer_note is None
    assert len(read.questions) == len(qa_pairs(call))
    assert read.agent_visible is False and read.fictional is True
    for q in read.questions:
        assert call.segments[q.span.segment_order].text[q.span.start : q.span.end] == q.span.text


def test_one_unlabelled_question_means_no_rate(corpus: Corpus) -> None:
    call = corpus.calls[STRESSED]
    first = qa_pairs(call)[0].question.order
    read = stress_read(
        call,
        corpus.company_calls("fict-02"),
        default_detector(),
        saved(corpus, STRESSED, drop=first),
    )
    assert read.non_answer_rate is None and len(read.questions) == len(qa_pairs(call)) - 1
    assert read.non_answer_note is not None and read.non_answer_note.code == "PARTIAL_LABELS"


def test_an_unclassified_call_says_so(corpus: Corpus) -> None:
    call = corpus.calls[STRESSED]
    read = stress_read(call, corpus.company_calls("fict-02"), default_detector())
    assert read.non_answer_rate is None and read.questions == []
    assert read.non_answer_note is not None and read.non_answer_note.code == "NOT_CLASSIFIED"


def test_labels_for_another_call_are_refused(corpus: Corpus) -> None:
    call = corpus.calls["fict-03-2026q3"]
    with pytest.raises(ValueError, match="passed to the read"):
        stress_read(
            call, corpus.company_calls("fict-03"), default_detector(), saved(corpus, STRESSED)
        )


# --- glint calls read and the API ---------------------------------------------------------------


@pytest.fixture
def raw(tmp_path: Path, corpus: Corpus) -> Path:
    raw = tmp_path / "raw"
    folder = raw / "calls" / "fictional"
    corpus_io.write(corpus, folder)
    save_classification(classified_dir(folder), saved(corpus, STRESSED))
    return raw


@pytest.mark.usefixtures("db_dir")
def test_cli_read_prints_the_rate_and_each_quote(raw: Path, corpus: Corpus) -> None:
    folder = raw / "calls" / "fictional"
    result = runner.invoke(app, ["calls", "read", STRESSED, "--from", str(folder), "--no-save"])
    assert result.exit_code == 0, result.output
    assert f"non-answer rate: {expected_rate(corpus, STRESSED):.2f}" in result.output
    assert "deflected" in result.output and "“" in result.output
    other = runner.invoke(
        app, ["calls", "read", "fict-03-2026q3", "--from", str(folder), "--no-save"]
    )
    assert "no question labels for this transcript yet" in other.output
