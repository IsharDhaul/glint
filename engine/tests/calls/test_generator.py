"""The fictional generator: same seed, same bytes; the shape and labels of what it writes."""

import os
import re
import subprocess
import sys
from datetime import date
from pathlib import Path

from glint.calls import corpus as corpus_io
from glint.calls import templates as tpl
from glint.calls.cli import corpus_digest
from glint.calls.corpus import Corpus
from glint.calls.generator import MIN_EARLIER_CALLS, N_CONTROLS, QUARTERS, generate
from glint.calls.model import CALL_ID_RE, qa_pairs, quarter_key
from glint.contracts.enums import AnswerLabel, CallSection

from .conftest import SEED


def _files(root: Path) -> dict[str, bytes]:
    return {str(p.relative_to(root)): p.read_bytes() for p in sorted(root.rglob("*.json"))}


def test_same_seed_same_bytes(tmp_path: Path, corpus_dir: Path) -> None:
    again = tmp_path / "again"
    corpus_io.write(generate(SEED), again)
    assert _files(again) == _files(corpus_dir)


def test_same_seed_same_bytes_across_processes_and_hash_seeds(corpus_dir: Path) -> None:
    """String hashing is randomised per process; the corpus must not depend on it."""
    code = (
        "import sys, tempfile, pathlib\n"
        "from glint.calls import corpus\n"
        "from glint.calls.cli import corpus_digest\n"
        "from glint.calls.generator import generate\n"
        "out = pathlib.Path(tempfile.mkdtemp()) / 'c'\n"
        f"files = corpus.write(generate({SEED}), out)\n"
        "print(corpus_digest(files, out))\n"
    )
    digests: set[str] = set()
    for hash_seed in ("1", "2"):
        env = {**os.environ, "PYTHONHASHSEED": hash_seed}
        res = subprocess.run(
            [sys.executable, "-c", code], env=env, capture_output=True, text=True, check=True
        )
        digests.add(res.stdout.strip())
    here = corpus_digest(list(corpus_dir.rglob("*.json")), corpus_dir)
    assert digests == {here}


def test_another_seed_gives_another_corpus(corpus_dir: Path, tmp_path: Path) -> None:
    other = tmp_path / "other"
    corpus_io.write(generate(SEED + 1), other)
    assert _files(other) != _files(corpus_dir)


def test_rewriting_replaces_the_corpus(tmp_path: Path) -> None:
    out = tmp_path / "fictional"
    corpus_io.write(generate(1), out)
    (out / "calls" / "stray.json").write_text("{}")
    corpus_io.write(generate(2), out)
    assert not (out / "calls" / "stray.json").exists()
    assert not out.with_name("fictional.tmp").exists()
    assert not out.with_name("fictional.old").exists()
    assert corpus_io.load(out).manifest.seed == 2


def test_twelve_companies_eight_quarters(corpus: Corpus) -> None:
    m = corpus.manifest
    assert len(m.companies) == 12
    assert m.quarters == list(QUARTERS) and len(QUARTERS) == 8
    assert len(corpus.calls) == 96 == len(m.calls)
    for c in m.companies:
        calls = corpus.company_calls(c.id)
        assert [x.quarter for x in calls] == list(QUARTERS)
        assert all(x.company_name == c.name for x in calls)
    assert "fict-03-2026q3" in corpus.calls  # the brief's demo call


def test_every_call_is_fictional_and_says_so(corpus: Corpus) -> None:
    for cid, call in corpus.calls.items():
        assert CALL_ID_RE.match(cid)
        assert call.fictional is True
        dumped = call.model_dump()
        assert "cik" not in dumped and "ticker" not in dumped
        assert "Fictional transcript" in call.segments[0].text
        assert f"{call.company_name} is not a real company" in call.segments[0].text


def test_call_dates_follow_their_quarter(corpus: Corpus) -> None:
    for call in corpus.calls.values():
        y, q = quarter_key(call.quarter)
        quarter_end = date(y, 3 * q, 30 if q in (2, 3) else 31)
        assert 24 <= (call.call_date - quarter_end).days <= 41
        assert call.call_date.weekday() < 5


def test_stress_quarters_have_history_and_controls_have_none(corpus: Corpus) -> None:
    companies = corpus.manifest.companies
    controls = [c for c in companies if c.stress_quarter is None]
    assert len(controls) == N_CONTROLS
    for c in companies:
        stressed = [
            lab.quarter
            for lab in corpus.labels.values()
            if lab.company_id == c.id and lab.stress_call
        ]
        if c.stress_quarter is None:
            assert stressed == []
        else:
            assert stressed == [c.stress_quarter]
            assert QUARTERS.index(c.stress_quarter) >= MIN_EARLIER_CALLS


def test_question_labels_match_the_transcript(corpus: Corpus) -> None:
    for cid, call in corpus.calls.items():
        lab = corpus.labels[cid]
        pairs = [(p.question.order, p.answer.order) for p in qa_pairs(call)]
        assert pairs == [(q.question_order, q.answer_order) for q in lab.questions]
        flagged = sum(q.label is not AnswerLabel.ANSWERED for q in lab.questions)
        assert lab.planted["deflection"][CallSection.QA].hits == flagged
        deflected = sum(q.label is AnswerLabel.DEFLECTED for q in lab.questions)
        if lab.stress_call:
            assert deflected >= 3
        else:
            assert deflected <= 1


def test_stress_calls_plant_more_hedging_and_a_tone_shift(corpus: Corpus) -> None:
    for c in corpus.manifest.companies:
        if c.stress_quarter is None:
            continue
        labs = {lab.quarter: lab for lab in corpus.labels.values() if lab.company_id == c.id}
        stressed = labs[c.stress_quarter]
        others = [lab for q, lab in labs.items() if q != c.stress_quarter]
        for sec in (CallSection.PREPARED, CallSection.QA):

            def target(lab: corpus_io.CallLabels, lex: str, sec: CallSection = sec) -> float:
                t = lab.planted[lex][sec].target_per_1000
                assert t is not None
                return t

            assert target(stressed, "hedging") > max(target(o, "hedging") for o in others)
            assert target(stressed, "negative") > max(target(o, "negative") for o in others)
            assert target(stressed, "positive") < min(target(o, "positive") for o in others)


def test_planted_spans_are_whole_sentences_inside_their_segment(corpus: Corpus) -> None:
    for cid, call in corpus.calls.items():
        for span in corpus.labels[cid].planted_spans:
            text = call.segments[span.segment_order].text
            sentence = text[span.start : span.end]
            assert sentence and sentence == sentence.strip()
            assert sentence[-1] in ".?"
            assert span.start == 0 or text[span.start - 1] == " "


def test_load_round_trips(corpus: Corpus, corpus_dir: Path) -> None:
    loaded = corpus_io.load(corpus_dir)
    assert loaded == corpus


def test_stress_history_floor_matches_config() -> None:
    """A stressed quarter must have enough earlier calls for its percentile (config, not code,
    sets the minimum; the generator's floor must keep up with it)."""
    from glint.contracts.config import load_stress  # noqa: PLC0415

    assert load_stress().min_history_calls <= MIN_EARLIER_CALLS


def _pattern(template: str) -> re.Pattern[str]:
    """A template as a regex: literal text, any slot filled with anything."""
    parts = re.split(r"\{[a-zA-Z0-9_]+\}", template)
    return re.compile(".+?".join(re.escape(p) for p in parts))


def test_answers_respond_to_the_question_asked(corpus: Corpus) -> None:
    """An answered question contains the lead written for exactly that question; a partly
    answered one, its partial answer. Topic sentences alone don't count as an answer."""
    for cid, call in corpus.calls.items():
        segs = {s.order: s for s in call.segments}
        for t in corpus.labels[cid].questions:
            if t.label is AnswerLabel.DEFLECTED:
                continue
            q_text, a_text = segs[t.question_order].text, segs[t.answer_order].text
            asked = [q for q in tpl.TOPICS[t.topic][0] if _pattern(q.text).fullmatch(q_text)]
            assert len(asked) == 1, (cid, t.question_order, q_text)
            want = asked[0].lead if t.label is AnswerLabel.ANSWERED else asked[0].partial
            assert _pattern(want).search(a_text), (cid, t.question_order, a_text)
