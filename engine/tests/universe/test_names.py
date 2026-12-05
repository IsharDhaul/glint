"""Display-name cleaner (WT-19 step 3)."""

import re
from pathlib import Path

import polars as pl
import pytest

from glint.universe.names import LEGAL_FORMS, display_name, display_names

NAMES = Path(__file__).parent / "fixtures" / "sec_company_names.txt"


@pytest.mark.parametrize(
    ("sec", "shown"),
    [
        ("Apple Inc.", "Apple"),
        ("JPMORGAN CHASE & CO", "JPMorgan Chase"),
        ("DANAHER CORP /DE/", "Danaher"),
        ("AMAZON COM INC", "Amazon.com"),
        ("MACY'S, INC.", "Macy's"),
        ("Wells Fargo & Company/MN", "Wells Fargo"),
        ("ALSOK Co Ltd./ADR", "Alsok"),
        ("NVIDIA CORP", "NVIDIA"),
        ("BANK OF AMERICA CORP /DE/", "Bank of America"),
        ("3M CO", "3M"),
        ("CSX CORP", "CSX"),
        ("MCDONALDS CORP", "McDonalds"),
        ("Linde plc", "Linde"),
        ("Accenture plc", "Accenture"),
        ("Booking Holdings Inc.", "Booking Holdings"),
        ("HP INC", "HP"),
        # Foreign legal forms (review findings): never "Genmab a" or "Telefonica S a".
        ("GENMAB A/S", "Genmab"),
        ("Ascendis Pharma A/S", "Ascendis Pharma"),
        ("FLSMIDTH & CO. A/S", "Flsmidth"),
        ("TELEFONICA S A", "Telefonica"),
        ("SOLVAY S A /ADR/", "Solvay"),
        ("NATUZZI S P A", "Natuzzi"),
        ("GRUPO TELEVISA, S.A.B.", "Grupo Televisa"),
        ("HERMES INTERNATIONAL S.C.A.", "Hermes International"),
        ("BETTERWARE DE MEXICO, S.A.P.I. DE C.V", "Betterware de Mexico"),
        ("Cia de Minas Buenaventura S.A.A.", "Cia de Minas Buenaventura"),
        ("HEINEKEN HOLDING N V", "Heineken Holding"),
        ("FERRELLGAS PARTNERS L P", "Ferrellgas Partners"),
        ("InoBat B.V.", "InoBat"),
        ("Turk Altin Isletmeleri A.S./ADR", "Turk Altin Isletmeleri"),
        ("DEUTSCHE LUFTHANSA A G   /FI", "Deutsche Lufthansa"),
        ("Unicaja Banco S.A/ADR", "Unicaja Banco"),  # "S.A/ADR" is not "A/S"
        ("British American Tobacco p.l.c.", "British American Tobacco"),
        # Capitals the filer chose, with only the legal form in lower case.
        ("APA Corp", "APA"),
        ("NIO Inc.", "NIO"),
        ("SES AI Corp", "SES AI"),
        ("BALL Corp", "Ball"),
        ("ELI LILLY & Co", "Eli Lilly"),
        ("PACIFIC GAS & ELECTRIC Co", "Pacific Gas & Electric"),
        # Brand casing and hyphens.
        ("SAP SE", "SAP"),
        ("ASML HOLDING NV", "ASML Holding"),
        ("ING GROEP NV", "ING Groep"),
        ("SNAP-ON INC", "Snap-On"),
        ("TRUSTCO BANK CORP N Y", "Trustco Bank Corp N Y"),
    ],
)
def test_known_names(sec: str, shown: str) -> None:
    assert display_name(sec) == shown


# Independent of the cleaner's own LEGAL_FORMS list, so a form it doesn't know still fails.
_LOWER_LETTER_TAIL = re.compile(r"\s[a-z]$")  # "Genmab a": a legal form cut in half
_DOTTED_TAIL = re.compile(r"(?:\b[A-Za-z]\.){2,}[A-Za-z]?\.?$")  # "S.A.B.", "N.V."
_SPACED_FORMS = re.compile(r"\s(?:S A|S P A|N V|L P|A G|A S|A/S)$", re.IGNORECASE)
KEPT_DOTTED = {"B.C.", "N.A."}  # British Columbia, a US bank's "National Association"


def test_no_display_name_ends_in_a_foreign_or_spaced_form() -> None:
    names = [n for n in NAMES.read_text().splitlines() if n.strip()]
    bad: list[tuple[str, str]] = []
    for n in names:
        shown = display_name(n) or ""
        dotted = _DOTTED_TAIL.search(shown)
        if (
            _LOWER_LETTER_TAIL.search(shown)
            or _SPACED_FORMS.search(shown)
            or (dotted and dotted[0].split(",")[-1] not in KEPT_DOTTED)
        ):
            bad.append((n, shown))
    assert bad == []


def test_mixed_case_keeps_the_filers_casing() -> None:
    assert display_name("eBay Inc.") == "eBay"
    assert display_name("iShares Gold Trust") == "iShares Gold Trust"


def test_a_name_that_is_only_a_legal_form_falls_back() -> None:
    assert display_name("INC") == "Inc"
    assert display_name(None) is None


def test_polars_expression_matches_the_scalar() -> None:
    df = pl.DataFrame({"name": ["APPLE INC", None, "Linde plc"]})
    assert df.select(display_names(pl.col("name"))).to_series().to_list() == [
        "Apple",
        None,
        "Linde",
    ]


_FORM_END = re.compile(
    r"(?:^|[\s,&])(?:"
    + "|".join(re.escape(f).replace(r"\ ", r"\s+") for f in LEGAL_FORMS)
    + r")\.?$",
    re.IGNORECASE,
)
_SLASH_CODE = re.compile(r"[/\\]\s*[A-Za-z]{0,4}\.?\s*[/\\]?\s*$")


def test_no_display_name_keeps_a_raw_sec_suffix() -> None:
    """Every company name in a real build (7,955 of them): no legal form, slash code or
    trailing punctuation is left, and nothing is emptied."""
    names = [n for n in NAMES.read_text().splitlines() if n.strip()]
    assert len(names) > 7000
    bad: list[tuple[str, str]] = []
    for n in names:
        shown = display_name(n)
        assert shown is not None
        if shown == " ".join(n.split()).strip():
            continue  # unchanged: nothing to strip (or only a legal form, kept as the fallback)
        if (
            not shown.strip()
            or _FORM_END.search(shown)
            or _SLASH_CODE.search(shown)
            or (shown[-1] in ",&-")
        ):
            bad.append((n, shown))
    assert bad == []


def test_unchanged_names_carry_no_suffix_either() -> None:
    """A name returned as-is must be one with nothing to strip, not a missed suffix."""
    names = [n for n in NAMES.read_text().splitlines() if n.strip()]
    missed = [
        n
        for n in names
        if display_name(n) == " ".join(n.split()).strip()
        and (_FORM_END.search(n.strip()) or _SLASH_CODE.search(n.strip()))
        and not _FORM_END.fullmatch(n.strip())
    ]
    assert missed == []
