"""Up-C detection (universe/upc.py) on real trimmed filings plus edge cases."""

from datetime import date
from pathlib import Path

import pytest

from glint.ingest.sec.covers import ClassCount, Cover, NciPercent, parse_instance
from glint.universe.classify import load_rules
from glint.universe.upc import common_classes, detect_up_c

DATA = Path(__file__).parents[1] / "ingest_sec" / "data"
RULE = load_rules().up_c
AS_OF = date(2026, 8, 1)


def real(name: str, cik: str, accn: str) -> Cover:
    classes, symbols, nci = parse_instance((DATA / name).read_bytes())
    return Cover(cik, accn, "10-Q", date(2026, 8, 12), name, classes, symbols, nci)


def cover(classes: dict[str | None, float], nci: list[float]) -> Cover:
    return Cover(
        "0000000001", "0000000001-26-000001", "10-Q", AS_OF, "x_htm.xml",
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
