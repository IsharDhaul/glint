"""PLAN.md §4.6, rule 1: fictional companies have `fict-NN` ids, no CIK and no ticker, and no
fictional name matches the SEC company list (names or tickers)."""

import pytest

from glint.calls.fiction import COMPANIES, collisions, invented_words
from glint.calls.generator import generate

from .conftest import sec_companies


def test_the_sec_list_fixture_is_the_full_list() -> None:
    real = sec_companies()
    assert len(real) > 10_000
    names = {n.upper() for n, _ in real}
    assert "APPLE INC." in names  # sanity: it is SEC's list, not a trimmed one


def test_no_fictional_name_or_id_touches_an_sec_company() -> None:
    assert collisions(sec_companies()) == []


def test_every_name_in_the_corpus_is_covered_by_the_check() -> None:
    """The check above covers every company, person and firm the generator writes."""
    corpus = generate(7)
    words = invented_words()
    for call in corpus.calls.values():
        assert call.company_name.split()[0].upper() in words
        for p in call.participants:
            if p.name == "Operator":
                continue
            assert p.name.split()[-1].upper() in words, p.name
            if p.role.startswith("Analyst, "):
                firm = p.role.removeprefix("Analyst, ")
                assert firm.split()[0].upper() in words


CLASHES: list[tuple[tuple[str, list[str]], str]] = [
    (("TESSALY ROBOTICS", []), "equals the real company"),
    (("Robotics Tessaly Inc", []), "appears in the real company"),
    (("Some Corp", ["QUILLMERE"]), "is the ticker of"),
    (("Some Corp", ["FICT"]), "fictional id"),
    (("Pellam Holdings", []), "firm Pellam Voss Research"),
    (("Corvath Industries", []), "person Ines Corvath"),
]


@pytest.mark.parametrize(("real", "expect"), CLASHES)
def test_the_check_catches_a_clash(real: tuple[str, list[str]], expect: str) -> None:
    found = collisions([real])
    assert found and any(expect in f for f in found), found


def test_ids_are_fict_numbers() -> None:
    assert [c.number for c in COMPANIES] == list(range(1, 13))
    assert len({c.name for c in COMPANIES}) == 12
