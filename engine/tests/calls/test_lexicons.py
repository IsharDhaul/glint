"""Glint's own lexicons (config/lexicons/) and how the templates use them: neutral text never
contains a term; a planted sentence contains exactly one term, of its own lexicon."""

from pathlib import Path

import pytest

from glint.calls import templates as tpl
from glint.calls.corpus import Corpus
from glint.calls.fiction import COMPANIES
from glint.calls.generator import LEXICONS
from glint.calls.model import sides
from glint.calls.text import Matcher, normalize_term
from glint.contracts.config import CONFIG_DIR, load_lexicons
from glint.contracts.enums import ParticipantSide

LEXICON_DIR = CONFIG_DIR / "lexicons"


@pytest.fixture(scope="module")
def matchers() -> dict[str, Matcher]:
    return {name: Matcher(lex.words) for name, lex in load_lexicons().items()}


def test_every_lexicon_the_generator_plants_is_in_config() -> None:
    assert set(load_lexicons()) == set(LEXICONS)


@pytest.mark.parametrize("path", sorted(LEXICON_DIR.glob("*.yaml")), ids=lambda p: p.stem)
def test_lexicon_file_is_ours_named_and_clean(path: Path) -> None:
    head = path.read_text().split("\nversion:")[0]
    assert "Glint's own" in head and "licence" in head  # our list; licence check before others
    lex = load_lexicons()[path.stem]
    assert lex.name == path.stem
    assert lex.words, "empty lexicon"
    normalized = [normalize_term(w) for w in lex.words]
    assert all(normalized), "a term with no words"
    assert len(set(normalized)) == len(normalized), "duplicate terms"
    assert all(w == w.lower().strip() for w in lex.words)


def _contains(outer: tuple[str, ...], inner: tuple[str, ...]) -> bool:
    n = len(inner)
    return any(outer[i : i + n] == inner for i in range(len(outer) - n + 1))


def test_no_term_sits_inside_another_lexicons_term() -> None:
    """Otherwise one sentence could count for two lexicons."""
    lexicons = {n: [normalize_term(w) for w in lex.words] for n, lex in load_lexicons().items()}
    for a, terms_a in lexicons.items():
        for b, terms_b in lexicons.items():
            if a == b:
                continue
            for ta in terms_a:
                for tb in terms_b:
                    assert not _contains(ta, tb), f"{b} term {tb} inside {a} term {ta}"


def _neutral_templates() -> list[str]:
    out = [
        tpl.OPERATOR_OPEN, tpl.IR_OPEN, tpl.OPERATOR_QA_OPEN, tpl.OPERATOR_NEXT,
        tpl.OPERATOR_CLOSE, tpl.CEO_OPEN, tpl.CEO_CLOSE, tpl.CFO_OPEN, tpl.CFO_CLOSE,
        *tpl.CEO_NEUTRAL, *tpl.CFO_NEUTRAL, *tpl.NON_ANSWER_FILLER,
    ]  # fmt: skip
    for questions, support in tpl.TOPICS.values():
        out += [t for q in questions for t in q] + list(support)
    for c in COMPANIES:
        out += [c.name, c.industry, *c.products, c.unit, c.ceo, c.cfo, c.ir]
    return out


def test_neutral_templates_contain_no_term(matchers: dict[str, Matcher]) -> None:
    for text in _neutral_templates():
        for name, m in matchers.items():
            assert m.find(text) == [], f"{name} term in neutral text: {text!r}"


def _planted_banks() -> dict[str, list[str]]:
    combos = [f"{lead} {clause}" for lead in tpl.HEDGE_LEADS for clause in tpl.HEDGE_CLAUSES]
    return {
        "hedging": [*combos, *tpl.HEDGE_FIXED],
        "uncertainty": list(tpl.UNCERTAINTY),
        "positive": list(tpl.POSITIVE),
        "negative": list(tpl.NEGATIVE),
        "deflection": list(tpl.DEFLECTION),
    }


def test_each_planted_template_has_exactly_one_term_of_its_lexicon(
    matchers: dict[str, Matcher],
) -> None:
    for lexicon, bank in _planted_banks().items():
        for text in bank:
            counts = {name: m.count(text) for name, m in matchers.items()}
            assert counts[lexicon] == 1 and sum(counts.values()) == 1, (lexicon, counts, text)


def test_in_the_corpus_every_hit_is_a_planted_one(
    corpus: Corpus, matchers: dict[str, Matcher]
) -> None:
    """Over the generated text (slots filled): each planted span holds one hit of its lexicon,
    and management text outside the planted spans holds none."""
    for cid, call in corpus.calls.items():
        side = sides(call)
        spans = corpus.labels[cid].planted_spans
        for seg in call.segments:
            if side[seg.speaker] is not ParticipantSide.MANAGEMENT:
                continue
            mine = [s for s in spans if s.segment_order == seg.order]
            for name, m in matchers.items():
                for hit in m.find(seg.text):
                    inside = [s for s in mine if s.start <= hit.start and hit.end <= s.end]
                    assert len(inside) == 1, f"{cid} seg {seg.order}: stray {name} {hit.term!r}"
                    assert inside[0].lexicon == name
            for s in mine:
                total = sum(m.count(seg.text[s.start : s.end]) for m in matchers.values())
                assert total == 1


def test_matcher_rules() -> None:
    m = Matcher(["we believe", "may", "don't"])
    text = "We   believe it. MAY be. Mayor. We don’t. may-be. 4.may"
    assert [x.term for x in m.find(text)] == ["we believe", "may", "don't"]
    assert m.find("") == [] and Matcher([]).find("anything") == []
    longest = Matcher(["too early", "too early to say"])
    assert [x.term for x in longest.find("It's too early to say.")] == ["too early to say"]


def test_word_rule() -> None:
    from glint.calls.text import word_count  # noqa: PLC0415

    assert word_count("We shipped 12,400 units, up 4.2% at $1,240.5 million.") == 9
    assert word_count("don't cold-chain I'll") == 3
    assert word_count("one, two") == 2
