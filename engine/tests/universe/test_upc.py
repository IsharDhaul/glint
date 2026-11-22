"""Up-C detection (universe/upc.py) on real trimmed filings plus edge cases."""

from datetime import date
from pathlib import Path

import pytest
from pydantic import ValidationError

from glint.ingest.sec.covers import ClassCount, Cover, NciPercent, parse_instance
from glint.universe.classify import load_rules
from glint.universe.upc import (
    UpCConfirm,
    UpCRule,
    common_classes,
    confirmed_up_c,
    detect_up_c,
    review_candidate,
)

DATA = Path(__file__).parents[1] / "ingest_sec" / "data"
RULE = load_rules().up_c
AS_OF = date(2026, 8, 1)


def real(name: str, cik: str, accn: str) -> Cover:
    classes, symbols, nci = parse_instance((DATA / name).read_bytes())
    return Cover(cik, accn, "10-Q", date(2026, 8, 12), name, classes, symbols, nci)


def cover(classes: dict[str | None, float], nci: list[float], cik: str = "0000000001") -> Cover:
    return Cover(
        cik, "0000000001-26-000001", "10-Q", AS_OF, "x_htm.xml",
        [ClassCount(m, v, AS_OF) for m, v in classes.items()], {},
        [NciPercent(date(2026, 6, 30), v) for v in nci],
    )  # fmt: skip


def test_avex_is_an_up_c_with_114m_economic_shares() -> None:
    """Golden-row expectation: about 114.0M (56,470,333 Class A + 57,571,367 Class B)."""
    upc = detect_up_c(real("avex-20260630-cover.xml", "0002096300", "0002096300-26-000022"), RULE)
    assert upc is not None
    assert upc.economic_shares == 114_041_700
    assert upc.as_of == date(2026, 8, 12) and upc.accn == "0002096300-26-000022"
    assert "CommonClassA 56,470,333 + CommonClassB 57,571,367 = 114,041,700" in upc.evidence
    assert "NCI ownership 49.5%" in upc.evidence


def test_ptlo_small_class_b_still_passes() -> None:
    """Portillo's Class B is 4.5% of the total, above min_class_share (0.04); NCI 4.5%."""
    upc = detect_up_c(real("ptlo-20260628-cover.xml", "0001871509", "0001871509-26-000056"), RULE)
    assert upc is not None and upc.economic_shares == 72_518_678 + 3_424_546


def test_googl_ordinary_dual_class_is_not_an_up_c() -> None:
    """Alphabet: three economic classes, no NCI ownership % → unchanged."""
    goog = real("goog-20260930-cover.xml", "0001652044", "0001652044-26-000084")
    assert len(common_classes(goog)) == 3
    assert detect_up_c(goog, RULE) is None


def test_brk_style_two_classes_without_nci_is_not_an_up_c() -> None:
    brk = cover({"us-gaap:CommonClassAMember": 488_450, "us-gaap:CommonClassBMember": 1.4e9}, [])
    assert detect_up_c(brk, RULE) is None


def test_nci_that_matches_no_class_is_not_an_up_c() -> None:
    """An ordinary NCI (a subsidiary) that doesn't line up with any class's share."""
    c = cover({"us-gaap:CommonClassAMember": 80e6, "us-gaap:CommonClassBMember": 20e6}, [0.35])
    assert detect_up_c(c, RULE) is None


@pytest.mark.parametrize(("gap", "matches"), [(0.009, True), (0.011, False)])
def test_tolerance(gap: float, matches: bool) -> None:
    c = cover(
        {"us-gaap:CommonClassAMember": 70e6, "us-gaap:CommonClassBMember": 30e6}, [0.30 + gap]
    )
    assert (detect_up_c(c, RULE) is not None) is matches


def test_tiny_matched_class_is_a_coincidence() -> None:
    """ALIT-style: a 1% earn-out class whose share happens to equal a 1% NCI."""
    c = cover({"us-gaap:CommonClassAMember": 99e6, "x:ClassB1Member": 1e6}, [0.01])
    assert RULE.min_class_share > 0.01
    assert detect_up_c(c, RULE) is None


def test_undimensioned_total_is_not_double_counted() -> None:
    c = cover(
        {None: 100e6, "us-gaap:CommonClassAMember": 60e6, "us-gaap:CommonClassBMember": 40e6},
        [0.40],
    )
    upc = detect_up_c(c, RULE)
    assert upc is not None and upc.economic_shares == 100e6


def test_preferred_and_treasury_members_are_not_common() -> None:
    c = cover(
        {"us-gaap:CommonClassAMember": 60e6, "us-gaap:CommonClassBMember": 40e6,
         "x:SeriesAPreferredStockMember": 5e6, "x:ClassATreasuryMember": 2e6},
        [0.40],
    )  # fmt: skip
    upc = detect_up_c(c, RULE)
    assert upc is not None and upc.economic_shares == 100e6


TWFG = ("twfg-20260630-cover.xml", "0002007596", "0002007596-26-000012")
OWL = ("owl-20260630-cover.xml", "0001823945", "0001823945-26-000040")
DKNG = ("dkng-20260630-cover.xml", "0001883685", "0001883685-26-000029")


def entry(cik: str, classes: tuple[str, ...] = ()) -> UpCConfirm:
    return UpCConfirm(
        cik=cik, ticker="X", source="10-K", quote="paired 1:1 with units", keyed_by="test",
        classes=classes,
    )  # fmt: skip


def test_twfg_nci_matches_the_two_unlisted_classes_together() -> None:
    """TWFG: Class B 7,277,651 + Class C 33,893,810 = 76.2% of the cover; NCI tagged 76.3%.
    No single class is within 1pp, so only the complement match finds it."""
    twfg = real(*TWFG)
    one_class = RULE.model_copy(update={"nci_tolerance": 0.01})
    upc = detect_up_c(twfg, one_class)
    assert upc is not None and upc.economic_shares == 54_051_794
    assert "the classes other than CommonClassA are 76.2%" in upc.evidence
    assert "NCI ownership 76.3%" in upc.evidence


def test_complement_is_not_tried_with_two_classes() -> None:
    """With two classes the complement of one is the other's share: nothing new to test."""
    c = cover({"us-gaap:CommonClassAMember": 70e6, "us-gaap:CommonClassBMember": 30e6}, [0.70])
    upc = detect_up_c(c, RULE)
    assert upc is not None and "the classes other than" not in upc.evidence


def test_owl_tags_no_nci_so_only_the_confirm_list_finds_it() -> None:
    """Blue Owl: Class A + C + D (B is 0) and no NCI % tagged; confirmed from its 10-K."""
    owl = real(*OWL)
    assert detect_up_c(owl, RULE) is None
    confirmed = RULE.confirmed_entry(OWL[1])
    assert confirmed is not None and confirmed.ticker == "OWL"
    upc = confirmed_up_c(owl, confirmed)
    assert upc is not None
    assert upc.economic_shares == 683_908_596 + 572_034_424 + 303_149_203
    assert "confirmed Up-C" in upc.evidence and "one -for-one basis" in upc.evidence


def test_confirmed_classes_restrict_the_sum() -> None:
    owl = real(*OWL)
    upc = confirmed_up_c(owl, entry(OWL[1], ("CommonClassA", "CommonClassC")))
    assert upc is not None and upc.economic_shares == 683_908_596 + 572_034_424


def test_confirmed_class_missing_from_the_cover_gives_none() -> None:
    """A named class gone from the cover means the structure changed: a person looks again."""
    assert confirmed_up_c(real(*OWL), entry(OWL[1], ("CommonClassA", "CommonClassV"))) is None


def test_dkng_is_excluded_and_never_a_candidate() -> None:
    """DraftKings' Class B has no economics and no paired unit."""
    dkng = real(*DKNG)
    assert RULE.is_excluded(DKNG[1])
    assert detect_up_c(dkng, RULE) is None
    assert review_candidate(dkng, RULE, None) is None


def test_review_candidate_lists_an_unconfirmed_no_nci_multiclass_cover() -> None:
    c = cover({"us-gaap:CommonClassAMember": 60e6, "us-gaap:CommonClassBMember": 40e6}, [])
    note = review_candidate(c, RULE, None)
    assert note is not None and "CommonClassA 60.0%" in note and "none tagged" in note


def test_review_candidate_skips_detected_confirmed_and_two_listed_classes() -> None:
    assert review_candidate(real(*TWFG), RULE, None) is None  # detected
    assert review_candidate(real(*OWL), RULE, None) is None  # confirmed
    goog = real("goog-20260930-cover.xml", "0001652044", "0001652044-26-000084")
    assert review_candidate(goog, RULE, None) is None  # GOOGL and GOOG both listed


def test_a_cik_in_both_lists_is_rejected() -> None:
    dup = {"cik": "0000000009", "ticker": "X", "source": "s", "quote": "q"}
    with pytest.raises(ValidationError, match="more than once"):
        UpCRule(
            nci_tolerance=0.01, min_class_share=0.04, candidate_min_ratio=1.05,
            confirmed=(UpCConfirm(**dup, keyed_by="k"),), excluded=(dup,),  # pyright: ignore[reportArgumentType]
        )  # fmt: skip


def test_every_configured_entry_is_a_ten_digit_cik_with_a_quote() -> None:
    for e in (*RULE.confirmed, *RULE.excluded):
        assert len(e.cik) == 10 and e.quote and "accn" in e.source


def test_combined_member_is_their_total_not_a_third_class() -> None:
    """ZETA's cover tags `CommonClassAAndCommonClassB` (A + B) next to CommonClassA and
    CommonClassB (10-Q accn 0001193125-26-453696)."""
    zeta = cover({
        "zeta:CommonClassAAndCommonClassBMember": 255_458_977,
        "us-gaap:CommonClassAMember": 231_820_551,
        "us-gaap:CommonClassBMember": 23_638_426,
    }, [])  # fmt: skip
    assert common_classes(zeta) == {
        "us-gaap:CommonClassAMember": 231_820_551,
        "us-gaap:CommonClassBMember": 23_638_426,
    }


def test_and_member_is_kept_unless_both_parts_are_present() -> None:
    c = cover({"x:CommonClassAAndCommonClassBMember": 50e6, "us-gaap:CommonClassAMember": 40e6}, [])
    assert len(common_classes(c)) == 2


@pytest.mark.parametrize(
    ("glint", "listed"), [(None, True), (100e6, False), (95.3e6, False), (95.2e6, True)]
)
def test_review_candidate_needs_the_cover_above_glints_count(
    glint: float | None, listed: bool
) -> None:
    """Cover total 100M: listed if ≥ 1.05 × Glint's shares, or Glint has no count."""
    assert RULE.candidate_min_ratio == 1.05
    c = cover({"us-gaap:CommonClassAMember": 60e6, "us-gaap:CommonClassBMember": 40e6}, [])
    assert (review_candidate(c, RULE, glint) is not None) is listed
