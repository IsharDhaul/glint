"""The fictional cast (PLAN.md §4.6, principle 13): twelve invented companies, their people, and
the invented research firms whose analysts dial in.

Every name here is made up. A test checks each company name, its distinctive word and each
analyst firm against the SEC company list (names and tickers), and `glint calls synth` checks the
company names again against the current build's companies before it writes anything. Companies
have an id like `fict-01` and never a CIK or a ticker.
"""

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass


@dataclass(frozen=True)
class FictionalCompany:
    number: int
    name: str
    industry: str
    products: tuple[str, str]  # two product lines the remarks talk about
    unit: str  # what they ship, for volume sentences
    ceo: str
    cfo: str
    ir: str  # investor relations, who reads the safe-harbour line


COMPANIES: tuple[FictionalCompany, ...] = (
    FictionalCompany(1, "Quillmere Instruments", "lab instruments",
                     ("bench spectrometers", "calibration services"), "instruments",
                     "Hester Vaun", "Odile Carrow", "Pim Aldane"),
    FictionalCompany(2, "Brantholt Foods", "packaged foods",
                     ("frozen meals", "snack bars"), "cases",
                     "Marek Solvarin", "Junia Pell", "Tobin Erst"),
    FictionalCompany(3, "Tessaly Robotics", "industrial robots",
                     ("welding arms", "service contracts"), "robots",
                     "Ines Corvath", "Radu Mellick", "Saskia Hune"),
    FictionalCompany(4, "Corvane Logistics", "freight logistics",
                     ("cold-chain trucking", "warehouse leasing"), "loads",
                     "Abel Ferrant", "Nadia Quist", "Lorne Patch"),
    FictionalCompany(5, "Ostrowen Health", "outpatient clinics",
                     ("imaging centres", "physical therapy"), "patient visits",
                     "Clemence Ivo", "Dorian Haske", "Yara Belline"),
    FictionalCompany(6, "Velmora Apparel", "apparel",
                     ("outerwear", "footwear"), "units",
                     "Silvan Treacy", "Margit Olen", "Cass Dunmore"),
    FictionalCompany(7, "Pyrrhan Waterworks", "water treatment",
                     ("filtration plants", "metering software"), "contracts",
                     "Ottilie Brask", "Fenwick Lay", "Rhea Mandry"),
    FictionalCompany(8, "Halvenmark Software", "business software",
                     ("payroll suite", "analytics add-on"), "seats",
                     "Joaquin Restle", "Petra Vandeleur", "Emrys Tollemere"),
    FictionalCompany(9, "Lunquist Materials", "building materials",
                     ("insulation panels", "roofing membranes"), "tons",
                     "Greer Okonma", "Bastian Holm", "Ivy Crennan"),
    FictionalCompany(10, "Sorrelby Kitchens", "restaurants",
                     ("dine-in restaurants", "delivery kitchens"), "covers",
                     "Lucan Primm", "Aurelie Dask", "Moss Whitacre"),
    FictionalCompany(11, "Kestavon Power", "power generation",
                     ("gas turbines", "grid batteries"), "megawatts",
                     "Thea Morrowind", "Casimir Ruel", "Nell Ashgrove"),
    FictionalCompany(12, "Druvale Semiconductor", "semiconductors",
                     ("sensor chips", "power chips"), "wafers",
                     "Wendeline Shaw", "Arno Kitteridge", "Bea Lomasney"),
)  # fmt: skip

# Invented research firms; each call has three or four analysts from these.
ANALYST_FIRMS: tuple[str, ...] = (
    "Pellam Voss Research",
    "Grantley Orme Partners",
    "Ostley Barrow Securities",
    "Quennell Hart Advisors",
    "Fairbrin Coyle Research",
    "Mardley Strand Capital",
)

ANALYST_NAMES: tuple[str, ...] = (
    "Ronan Tilsey",
    "Priya Valcourt",
    "Gideon Marrable",
    "Lotte Brennagh",
    "Kofi Annerley",
    "Selma Achterberg",
    "Dario Quennby",
    "Harriet Oyelaran",
    "Teodor Plimsoll",
    "Maeve Castellane",
    "Ilan Whitcombe",
    "Ruth Okafor",
)

OPERATOR = "Operator"


def distinctive_word(name: str) -> str:
    """The invented word in a company name ("Tessaly" in "Tessaly Robotics")."""
    return name.split(maxsplit=1)[0]


def company(number: int) -> FictionalCompany:
    for c in COMPANIES:
        if c.number == number:
            return c
    raise KeyError(number)


_WORD_RE = re.compile(r"[A-Z0-9]+")


def _words(text: str) -> set[str]:
    return set(_WORD_RE.findall(text.upper()))


def invented_words() -> dict[str, str]:
    """Every invented word in the cast → where it comes from: each company's distinctive word,
    every person's surname and the invented words in each analyst firm's name."""
    out: dict[str, str] = {}
    for c in COMPANIES:
        out[distinctive_word(c.name).upper()] = f"company {c.name}"
        for person in (c.ceo, c.cfo, c.ir):
            for w in _words(person.split()[-1]):
                out[w] = f"person {person}"
    for a in ANALYST_NAMES:
        for w in _words(a.split()[-1]):
            out[w] = f"analyst {a}"
    for f in ANALYST_FIRMS:
        for w in _words(" ".join(f.split()[:2])):
            out[w] = f"firm {f}"
    return out


def collisions(real: Iterable[tuple[str, Sequence[str]]]) -> list[str]:
    """Where the fictional cast touches a real company: a company name equal to a real name, or
    an invented word that is a word of a real name or equal to a real ticker. Empty means none.
    `real` is (name, tickers) per company."""
    invented = invented_words()
    ours = {" ".join(sorted(_words(c.name))): c.name for c in COMPANIES}
    ids = {f"FICT-{c.number:02d}" for c in COMPANIES} | {"FICT"}
    found: list[str] = []
    for name, tickers in real:
        words = _words(name)
        if (full := " ".join(sorted(words))) in ours:
            found.append(f"{ours[full]} equals the real company {name!r}")
        for w in sorted(words & invented.keys()):
            found.append(f"{invented[w]}: {w!r} appears in the real company {name!r}")
        for t in tickers:
            u = t.upper()
            if u in invented:
                found.append(f"{invented[u]}: {u!r} is the ticker of {name!r}")
            if u in ids:
                found.append(f"fictional id {u!r} is the ticker of {name!r}")
    return found
