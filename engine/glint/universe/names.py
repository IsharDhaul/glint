"""Display names (WT-19): one server-side cleaner for `companies.display_name`.

SEC names carry filing artefacts: legal forms ("INC", "Corp.", "plc"), state or listing codes
after a slash ("/DE/", "INC/VA/", "PLC\\UK", "Ltd./ADR") and, for about a third of filers, all
capitals. Search, the palette, reports and agents show the cleaned name; `companies.name` keeps
the SEC's own text for anything that needs the legal name.

1. Trailing slash codes go first, then trailing legal forms (with a comma or "&" before them),
   repeatedly: "ALSOK Co Ltd./ADR" → "ALSOK", "JPMORGAN CHASE & CO" → "JPMORGAN CHASE".
2. A name with no lower-case letter is re-cased word by word: small words in lower case (not
   first), acronyms kept (`CASE_EXCEPTIONS`, a word with a digit, "&" or ".", a word with no
   vowel, a one- or two-letter word), "Mc" names and apostrophes handled, otherwise Title case.
   A name the filer wrote in mixed case keeps the filer's casing.
3. If cleaning would leave nothing, the SEC name with only its slash codes removed is used.

Pure: no I/O. A rule change here changes every build's display names (rebuild to see it).
"""

import re

import polars as pl

# Legal forms, matched as whole trailing tokens (case-insensitive, optional final period).
LEGAL_FORMS = (
    "incorporated", "inc", "corporation", "corp", "co", "ltd", "limited", "plc", "llc",
    "l.l.c", "lp", "l.p", "llp", "l.l.p", "nv", "n.v", "sa", "s.a", "sab de cv", "s.a.b. de c.v",
    "sa de cv", "s.a. de c.v", "ag", "se", "asa", "ab", "oyj", "spa", "s.p.a", "a/s", "a s",
    "kk", "k.k", "bhd", "berhad", "tbk", "pt", "nl", "n.l", "public ltd co", "public ltd",
    "public limited company", "public limited",
)  # fmt: skip

# Words an all-capitals name keeps in a set casing (acronyms with vowels, brand casing).
CASE_EXCEPTIONS: dict[str, str] = {
    w.upper(): w
    for w in (
        "ABM", "ADT", "AES", "AGCO", "AIG", "AMC", "AMETEK", "ANSYS", "AT&T", "ATI", "BOK",
        "CACI", "CBIZ", "CBRE", "CF", "CME", "CNA", "CNO", "CNX", "DTE", "EOG", "EPAM", "EQT",
        "ESAB", "FMC", "FNB", "GATX", "GEO", "HCA", "HEICO", "IAC", "IBM", "ICU", "IDEX",
        "IDEXX", "IPG", "IQVIA", "ITT", "JPMorgan", "KBR", "KLA", "LKQ", "LPL", "MDU", "MGIC",
        "MGM", "MKS", "MSA", "MSCI", "NCR", "NETGEAR", "NI", "NOV", "NVIDIA", "NVR", "OGE",
        "ONEOK", "OSI", "PACCAR", "PBF", "PDF", "PG&E", "PJT", "PPG", "PTC", "RBC", "RLI",
        "ROBLOX", "SBA", "SEI", "SITE", "SLM", "SPX", "STAAR", "TEGNA", "TJX", "TKO", "UGI",
        "UMB", "USANA", "VEON", "VSE", "WEC", "WEX", "WSFS", "XPEL", "iShares", "eBay",
        "iRobot", "eHealth", "DoorDash", "PayPal", "BlackRock", "FedEx", "HubSpot",
        "UnitedHealth", "NextEra", "PepsiCo", "ConocoPhillips", "GoDaddy", "AutoZone",
        "CarMax", "DexCom", "FirstEnergy", "CenterPoint", "WillScot", "McCormick", "USA",
        "XPO", "VICI", "L3Harris", "MetLife", "NiSource", "ResMed", "PulteGroup", "KeyCorp",
        "VeriSign", "MercadoLibre", "STERIS",
    )
}  # fmt: skip

SMALL_WORDS = frozenset(
    {"A", "AN", "AND", "AS", "AT", "BY", "DE", "DEL", "DES", "DI", "DU", "E", "EL", "EN", "FOR",
     "IN", "LA", "LE", "OF", "ON", "OR", "THE", "TO", "UND", "VE", "VON", "Y"}
)  # fmt: skip

_VOWELS = frozenset("AEIOUY")
_ROMAN = re.compile(r"^[IVX]+$")
_DOMAIN = re.compile(r"^([A-Z0-9&-]+)\.(COM|NET|ORG|AI|IO)$")
_SLASH_TAIL = re.compile(r"\s*[/\\]\s*[A-Za-z]{0,4}\.?\s*[/\\]?\s*$")
_FORMS = "|".join(
    re.escape(f).replace(r"\ ", r"\s+") for f in sorted(LEGAL_FORMS, key=len, reverse=True)
)
_FORM_TAIL = re.compile(rf"(?:[\s,&]|^)(?:{_FORMS})\.?\s*$", re.IGNORECASE)
_AND_COMPANY = re.compile(r"\s*&\s*company\.?\s*$", re.IGNORECASE)  # "Wells Fargo & Company"
_DOT_COM = re.compile(r"\s+COM$")  # SEC's "AMAZON COM INC" is Amazon.com, Inc.
_STRAY_DOT = re.compile(r"(\b[A-Za-z]{3,})\.$")  # a final period after a word (not "U.S.")
_TRIM = " ,&-"


def strip_suffixes(name: str) -> str:
    """Remove trailing slash codes and legal forms until none is left."""
    out = " ".join(name.split())
    while True:
        before = out
        out = _SLASH_TAIL.sub("", out).rstrip(_TRIM)
        out = _AND_COMPANY.sub("", out).rstrip(_TRIM)
        out = _FORM_TAIL.sub("", out).rstrip(_TRIM)
        out = _STRAY_DOT.sub(r"\1", out)  # "GROUP. INC." leaves "GROUP."
        if out == before:
            return out


def _case_part(part: str) -> str:
    """One hyphen- or apostrophe-free piece of an upper-case word."""
    if not part:
        return part
    if part.upper() in CASE_EXCEPTIONS:
        return CASE_EXCEPTIONS[part.upper()]
    if "." in part.rstrip("."):
        domain = _DOMAIN.match(part)
        if domain:  # "AMAZON.COM" → "Amazon.com", "GAXOS.AI" → "Gaxos.ai"
            return _case_part(domain[1]) + "." + domain[2].lower()
        if all(len(s) <= 2 for s in part.split(".")):
            return part  # initials: "U.S.", "W.W."
        return ".".join(_case_part(s) for s in part.split("."))
    if part.endswith(".") and len(part) > 1:
        return _case_part(part[:-1]) + "."  # "GROUP." → "Group."
    letters = [ch for ch in part if ch.isalpha()]
    if _ROMAN.match(part):
        return part  # "Acquisition Corp III"
    if not letters or len(letters) <= 2 or not _VOWELS & set(letters):
        return part  # an acronym: "HP", "CSX", "3M"
    if any(ch.isdigit() for ch in part) or "&" in part:
        return part  # "S&P", "8X8"
    if part.startswith("MC") and len(part) > 4:
        return "Mc" + part[2:].capitalize()
    return part.capitalize()


def _case_word(word: str, first: bool) -> str:
    if word in CASE_EXCEPTIONS:
        return CASE_EXCEPTIONS[word]
    if not first and word in SMALL_WORDS:
        return word.lower()
    out: list[str] = []
    for i, piece in enumerate(word.split("'")):
        if i and len(piece) <= 1:  # possessive or contraction: MACY'S → Macy's
            out.append(piece.lower())
            continue
        out.append("-".join(_case_part(p) for p in piece.split("-")))
    return "'".join(out)


def recase(name: str) -> str:
    """Title case for a name written in capitals; a mixed-case name is returned unchanged."""
    if any(ch.islower() for ch in name):
        return name
    words = _DOT_COM.sub(".COM", name).split()
    return " ".join(_case_word(w, i == 0) for i, w in enumerate(words))


def display_name(name: str | None) -> str | None:
    """The cleaned name shown by search, the palette, reports and agents."""
    if name is None:
        return None
    stripped = strip_suffixes(name)
    if not stripped:
        stripped = _SLASH_TAIL.sub("", " ".join(name.split())).strip() or name.strip()
    return recase(stripped)


def display_names(names: pl.Expr) -> pl.Expr:
    """`display_name` over a column (for the build's companies table)."""
    return names.map_elements(display_name, return_dtype=pl.String)
