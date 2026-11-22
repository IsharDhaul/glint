"""Separately listed share classes from a filing's cover page (WT-01). Pure.

A multi-class company whose classes each trade under their own symbol (HEI/HEI.A, LEN/LEN.B,
BRK.A/BRK.B) has one market cap per listing; the company's is their sum, each class priced at its
own close. The cover page of the latest 10-K/10-Q states every class's shares
(`dei:EntityCommonStockSharesOutstanding` by `StatementClassOfStockAxis`) and its symbol
(`dei:TradingSymbol` on the same member), so no person needs to key them.

Rule: 2+ common classes (`upc.common_classes`) with shares > 0, and every one of them has a
trading symbol on the cover. One unlisted class (GOOGL's Class B, META's Class B) and the company
gets nothing: an unlisted class may not be economic, and pricing it at a listed close would assume
it is. Up-Cs get nothing either (`is_up_c` wins; their count is the summed cover classes).

The cover's symbol is matched to one of the company's own SEC tickers so it meets the price
data: the canonical spelling first (CRD-A → CRD.A), else the one ticker equal to it with the
punctuation removed (Brown-Forman's cover says BFA/BFB, SEC lists BF.A/BF.B).

Some registrants list things that aren't classes of one equity (separate commodity funds, debt,
operating-partnership unit series): `cover_excluded` in config/share_classes.yaml names them with
the evidence, and wins.
"""

import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict, Field

from glint.core.settings import REPO_ROOT
from glint.ingest.sec.covers import Cover
from glint.universe.tickers import canonical_symbol
from glint.universe.upc import common_classes

SHARE_CLASSES_PATH = REPO_ROOT / "config" / "share_classes.yaml"
EXCLUDED_KEY = "cover_excluded"
_PUNCT = re.compile(r"[^A-Z0-9]")


class ListedClassExclude(BaseModel):
    """A registrant whose cover-listed classes must never be summed into one market cap."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    cik: str = Field(pattern=r"^\d{10}$")
    ticker: str
    reason: str  # what the listings are, with the filing it comes from


def load_exclusions(path: Path = SHARE_CLASSES_PATH) -> dict[str, ListedClassExclude]:
    doc: dict[str, Any] = yaml.safe_load(path.read_text()) or {}
    raw: list[Any] = doc.get(EXCLUDED_KEY) or []
    entries = [ListedClassExclude.model_validate(e) for e in raw]
    return {e.cik: e for e in entries}


@dataclass(frozen=True)
class ListedClass:
    ticker: str  # one of the company's SEC tickers when the symbol matches one
    symbol: str  # as the cover states it
    member: str  # StatementClassOfStockAxis member
    shares: float
    as_of: date  # cover-page date of this class's count
    accn: str
    form: str


def match_ticker(symbol: str, tickers: list[str]) -> str:
    """The company's ticker for a cover symbol: canonical spelling, else the unique ticker equal
    to it without punctuation, else the canonical spelling (it then finds no price)."""
    canon = canonical_symbol(symbol)
    if canon in tickers:
        return canon
    bare = _PUNCT.sub("", canon)
    hits = [t for t in tickers if _PUNCT.sub("", t.upper()) == bare]
    return hits[0] if len(hits) == 1 else canon


def listed_classes(
    cover: Cover,
    tickers: list[str],
    *,
    is_up_c: bool,
    excluded: frozenset[str] = frozenset(),
) -> list[ListedClass]:
    """One record per cover class when every common class with shares is separately listed;
    otherwise none. The caller passes the latest 10-K/10-Q cover of a domestic filer."""
    if is_up_c or cover.cik in excluded:
        return []
    classes = {m: v for m, v in common_classes(cover).items() if v > 0}
    if len(classes) < 2 or None in classes:
        return []
    symbols = {m: (cover.symbols.get(m) or "").strip() for m in classes if m is not None}
    if not all(symbols.values()):
        return []
    as_of: dict[str | None, date] = {}
    for c in cover.classes:  # the date of the count common_classes kept (the largest)
        if c.member in classes and c.shares == classes[c.member]:
            as_of[c.member] = max(c.as_of, as_of.get(c.member, c.as_of))
    out = [
        ListedClass(
            ticker=match_ticker(symbols[m], tickers),
            symbol=symbols[m],
            member=m,
            shares=classes[m],
            as_of=as_of[m],
            accn=cover.accn,
            form=cover.form,
        )
        for m in classes
        if m is not None
    ]
    if len({c.ticker for c in out}) < len(out):  # two classes on one symbol: not separately listed
        return []
    return out
