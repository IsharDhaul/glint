"""Stress features recover what the generator planted (WT-28 "Done when", box 2), and the
percentile, history and null rules hold."""

from datetime import date

import pytest

from glint.calls.corpus import Corpus
from glint.calls.features import (
    DIFF_SUFFIX,
    TONE_NET,
    Detector,
    StressConfigError,
    earlier_calls,
    features_for,
    measure,
    percentile,
    values,
)
from glint.calls.generator import RATE_LEXICONS, generate
from glint.contracts.calls import Call, Participant, Segment, StressFeature
from glint.contracts.config import Lexicon, StressConfig, load_lexicons, load_stress
from glint.contracts.enums import CallSection, NoteCode, ParticipantSide

P, Q = CallSection.PREPARED, CallSection.QA


@pytest.fixture(scope="module")
def detector() -> Detector:
    return Detector(load_stress(), load_lexicons())


def _by_key(feats: list[StressFeature]) -> dict[tuple[str, CallSection | None], StressFeature]:
    return {(f.name, f.section): f for f in feats}


def tolerance(words: int) -> float:
    """Half a planted sentence: the closest whole number of sentences to a target rate is at
    most half a sentence away (docs/decisions/WT-28.md)."""
    return 500 / words + 1e-9


@pytest.mark.parametrize("seed", [7, 11, 2026])
def test_features_recover_the_planted_rates(seed: int, detector: Detector) -> None:
    corpus = generate(seed)
    errors: list[float] = []
    for cid, call in corpus.calls.items():
        lab = corpus.labels[cid]
        m = measure(call, detector.matchers)
        vals = values(m, detector.features)
        for lex, sections in lab.planted.items():
            for sec, planted in sections.items():
                assert m.hits[lex][sec] == planted.hits, (cid, lex, sec)
                assert m.words[sec] == planted.words, (cid, sec)
                rate = vals[(lex, sec)].rate
                assert rate is not None
                assert rate == pytest.approx(planted.hits * 1000 / planted.words)
                if planted.target_per_1000 is not None:
                    err = abs(rate - planted.target_per_1000)
                    assert err <= tolerance(planted.words), (cid, lex, sec, rate, planted)
                    errors.append(err * planted.words / 1000)
    assert sum(errors) / len(errors) < 0.3  # in sentences; ~0.24 when rounding is uniform


def test_tone_net_and_differences(corpus: Corpus, detector: Detector) -> None:
    for call in list(corpus.calls.values())[:16]:
        v = values(measure(call, detector.matchers), detector.features)
        for sec in (P, Q):
            pos, neg, net = (
                v[("positive", sec)].rate,
                v[("negative", sec)].rate,
                v[(TONE_NET, sec)].rate,
            )
            assert pos is not None and neg is not None and net == pytest.approx(pos - neg)
        for f in detector.features:
            qa, prep = v[(f, Q)].rate, v[(f, P)].rate
            assert qa is not None and prep is not None
            assert v[(f + DIFF_SUFFIX, None)].rate == pytest.approx(qa - prep)


def test_percentile_is_mid_rank() -> None:
    assert percentile(5, [1, 2, 3, 4]) == 1.0
    assert percentile(0, [1, 2, 3, 4]) == 0.0
    assert percentile(2.5, [1, 2, 3, 4]) == 0.5
    assert percentile(2, [1, 2, 2, 3]) == 0.5
    assert percentile(7, [7, 7, 7, 7]) == 0.5


def test_fewer_than_four_earlier_calls_is_not_enough_history(
    corpus: Corpus, detector: Detector
) -> None:
    assert detector.config.min_history_calls == 4
    for c in corpus.manifest.companies:
        calls = corpus.company_calls(c.id)
        for i, call in enumerate(calls):
            feats, _, n = features_for(call, calls, detector)
            assert n == i
            for f in feats:
                assert f.rate_per_1000 is not None
                if i < 4:
                    assert f.percentile is None
                    assert f.note is not None and f.note.code is NoteCode.INSUFFICIENT_HISTORY
                    assert f.note.message == (
                        f"Not enough history: {i} earlier call{'' if i == 1 else 's'}, 4 needed"
                    )
                else:
                    assert f.percentile is not None and 0 <= f.percentile <= 1
                    assert f.note is None


def test_history_is_the_same_company_and_strictly_earlier(corpus: Corpus) -> None:
    every = list(corpus.calls.values())
    call = corpus.calls["fict-03-2026q1"]
    earlier = earlier_calls(call, every)
    assert [c.quarter for c in earlier] == ["2024Q4", "2025Q1", "2025Q2", "2025Q3", "2025Q4"]
    assert {c.company_id for c in earlier} == {"fict-03"}


@pytest.mark.parametrize("seed", [7, 11, 2026])
def test_a_stressed_call_stands_out_against_its_own_history(seed: int, detector: Detector) -> None:
    """Planted stress is the top of the company's own range on hedging, uncertainty, negative
    tone and non-answers, and the bottom on net tone. (Positive tone in Q&A has too few hits to
    rank reliably on its own, which is why tone_net exists.)"""
    corpus = generate(seed)
    stressed = [lab for lab in corpus.labels.values() if lab.stress_call]
    assert len(stressed) == 9
    for lab in stressed:
        call = corpus.calls[lab.call_id]
        f = _by_key(features_for(call, corpus.company_calls(call.company_id), detector)[0])
        for sec in (P, Q):
            for name in ("hedging", "uncertainty", "negative"):
                assert f[(name, sec)].percentile == 1.0, (lab.call_id, name, sec)
            assert f[(TONE_NET, sec)].percentile == 0.0, (lab.call_id, sec)
            assert f[("positive", P)].percentile == 0.0
        assert f[("deflection", Q)].percentile == 1.0


def test_evidence_is_verbatim_and_from_management(corpus: Corpus, detector: Detector) -> None:
    for call in list(corpus.calls.values())[:24]:
        m = measure(call, detector.matchers)
        names = {p.name for p in call.participants if p.side is ParticipantSide.MANAGEMENT}
        assert len(m.evidence) == sum(sum(h.values()) for h in m.hits.values())
        for e in m.evidence:
            seg = call.segments[e.segment_order]
            assert seg.speaker in names
            assert seg.text[e.start : e.end] == e.text
            assert e.feature in detector.matchers


def _tiny_call(qa_management: bool) -> Call:
    segs = [
        Segment(order=0, section=P, speaker="Ana", text="We believe the plan works."),
        Segment(order=1, section=Q, speaker="Cy", text="Is it uncertain?"),
    ]
    if qa_management:
        segs.append(Segment(order=2, section=Q, speaker="Ana", text="It is uncertain."))
    return Call(
        id="fict-01-2026q3",
        company_id="fict-01",
        company_name="Quillmere Instruments",
        quarter="2026Q3",
        call_date=date(2026, 10, 29),
        participants=[
            Participant(name="Ana", role="CEO", side=ParticipantSide.MANAGEMENT),
            Participant(name="Cy", role="Analyst", side=ParticipantSide.ANALYST),
        ],
        segments=segs,
    )


def test_only_management_words_count(detector: Detector) -> None:
    m = measure(_tiny_call(True), detector.matchers)
    assert m.words == {P: 5, Q: 3}
    assert m.hits["hedging"] == {P: 1, Q: 0}
    assert m.hits["uncertainty"] == {P: 0, Q: 1}  # the analyst's "uncertain" is not counted
    v = values(m, detector.features)
    assert v[("hedging", P)].rate == pytest.approx(200.0)


def test_no_management_words_is_missing_not_zero(detector: Detector) -> None:
    v = values(measure(_tiny_call(False), detector.matchers), detector.features)
    for f in detector.features:
        qa = v[(f, Q)]
        assert qa.rate is None and qa.note is not None
        assert qa.note.code is NoteCode.MISSING_INPUT
        assert v[(f + DIFF_SUFFIX, None)].rate is None
        assert v[(f, P)].rate is not None


def test_config_switches_features_and_refuses_unknown_ones() -> None:
    lex = load_lexicons()
    base = load_stress()
    some = base.model_copy(update={"features": {"hedging": True, "tone_net": False}})
    assert Detector(some, lex).features == ("hedging",)
    bad = base.model_copy(update={"features": {"hedging": True, "sentiment": True}})
    with pytest.raises(StressConfigError, match="sentiment"):
        Detector(bad, lex)
    assert set(load_stress().features) == {*RATE_LEXICONS, "deflection", TONE_NET}
    assert all(load_stress().features.values())


def test_detector_version_changes_with_the_word_lists() -> None:
    lex = load_lexicons()
    cfg: StressConfig = load_stress()
    v1 = Detector(cfg, lex).version
    changed = dict(lex)
    changed["hedging"] = Lexicon(version=1, name="hedging", words=[*lex["hedging"].words, "maybe"])
    assert Detector(cfg, changed).version != v1
    assert Detector(cfg, lex).version == v1
    assert v1.startswith("glint-stress/1+lexicons.")
