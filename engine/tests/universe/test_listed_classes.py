"""Separately listed cover-page classes (universe/listed_classes.py) on real trimmed filings plus
edge cases."""

from datetime import date
from pathlib import Path

from glint.ingest.sec.covers import ClassCount, Cover, parse_instance
from glint.universe.listed_classes import listed_classes, load_exclusions, match_ticker

DATA = Path(__file__).parents[1] / "ingest_sec" / "data"
AS_OF = date(2026, 8, 1)


def real(name: str, cik: str, accn: str) -> Cover:
    classes, symbols, nci = parse_instance((DATA / name).read_bytes())
    return Cover(cik, accn, "10-Q", date(2026, 9, 1), name, classes, symbols, nci)


def cover(classes: dict[str | None, float], symbols: dict[str, str]) -> Cover:
    return Cover(
        "0000000001", "0000000001-26-000001", "10-Q", AS_OF, "x_htm.xml",
        [ClassCount(m, v, AS_OF) for m, v in classes.items()], symbols, [],
    )  # fmt: skip


A, B = "us-gaap:CommonClassAMember", "us-gaap:CommonClassBMember"


def test_heico_both_classes_listed() -> None:
    hei = real("hei-listed-classes-cover.xml", "0000046619", "0000046619-26-000020")
    out = listed_classes(hei, ["HEI", "HEI.A"], is_up_c=False)
    assert [(c.ticker, c.shares, c.as_of) for c in out] == [
        ("HEI", 55_241_647, date(2026, 8, 25)),
        ("HEI.A", 84_515_758, date(2026, 8, 25)),
    ]
    assert {c.accn for c in out} == {"0000046619-26-000020"} and out[0].form == "10-Q"


def test_brown_forman_cover_symbols_match_sec_tickers() -> None:
    """The cover says BFA/BFB; SEC (and the price data) say BF.A/BF.B. The notes' BF28 symbol is
    on another axis and isn't a class."""
    bf = real("bf-listed-classes-cover.xml", "0000014693", "0000014693-26-000052")
    out = listed_classes(bf, ["BF.B", "BF.A"], is_up_c=False)
    assert [(c.symbol, c.ticker, c.shares) for c in out] == [
        ("BFA", "BF.A", 168_480_849),
        ("BFB", "BF.B", 290_383_416),
    ]


def test_alphabet_unlisted_class_b_gives_nothing() -> None:
    """GOOGL and GOOG are listed, Class B isn't: no records (never assume it's economic)."""
    goog = real("goog-20260930-cover.xml", "0001652044", "0001652044-26-000084")
    assert listed_classes(goog, ["GOOGL", "GOOG", "GOOGM", "GOOGN"], is_up_c=False) == []


def test_up_c_gets_nothing() -> None:
    c = cover({A: 10e6, B: 5e6}, {A: "XYZ", B: "XYZB"})
    assert len(listed_classes(c, ["XYZ", "XYZB"], is_up_c=False)) == 2
    assert listed_classes(c, ["XYZ", "XYZB"], is_up_c=True) == []


def test_excluded_cik_gets_nothing() -> None:
    c = cover({A: 10e6, B: 5e6}, {A: "XYZ", B: "XYZB"})
    assert listed_classes(c, ["XYZ", "XYZB"], is_up_c=False, excluded=frozenset({c.cik})) == []


def test_zero_share_class_is_ignored_and_one_left_is_not_enough() -> None:
    c = cover({A: 10e6, B: 0.0, "us-gaap:CommonClassCMember": 3e6},
              {A: "XYZ", "us-gaap:CommonClassCMember": "XYZC"})  # fmt: skip
    assert [x.ticker for x in listed_classes(c, ["XYZ", "XYZC"], is_up_c=False)] == ["XYZ", "XYZC"]
    assert listed_classes(cover({A: 10e6, B: 0.0}, {A: "XYZ"}), ["XYZ"], is_up_c=False) == []


def test_undimensioned_count_or_shared_symbol_gives_nothing() -> None:
    assert listed_classes(cover({None: 10e6}, {"": "XYZ"}), ["XYZ"], is_up_c=False) == []
    same = cover({A: 10e6, B: 5e6}, {A: "XYZ", B: "XYZ"})
    assert listed_classes(same, ["XYZ"], is_up_c=False) == []


def test_match_ticker() -> None:
    assert match_ticker("CRD-A", ["CRD.A", "CRD.B"]) == "CRD.A"
    assert match_ticker("WSOB", ["WSO", "WSO.B"]) == "WSO.B"
    assert match_ticker("HVTA", ["HVT", "HVT.A"]) == "HVT.A"
    assert match_ticker("WLYB", ["WLY", "WLYB"]) == "WLYB"
    assert match_ticker("ZZZ", ["XYZ"]) == "ZZZ"  # no match: canonical spelling, finds no price


def test_config_exclusions_carry_evidence() -> None:
    ex = load_exclusions()
    assert {e.ticker for e in ex.values()} == {"USCI", "YSAG", "ESBA", "SF"}
    assert all(len(e.reason) > 40 for e in ex.values())
