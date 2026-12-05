"""Claims (WT-29 step 2): every figure in a digest with a value becomes one claim.

A claim is what a number in a report points at: value, unit, source (kind and id), basis, period,
accession, filed date and build id (`contracts.research.Claim`). Claim keys are the digest's
figure keys, unique within a report.

`unresolved(text, digest)` is the other half of "every number resolves to a claim": the figures
in a piece of prose that no claim, provenance date or verbatim quote accounts for. A figure in
prose resolves when

1. it matches a claim's displayed value, using the gateway's own figure reader (the digits
   exactly, and whatever the prose states about "$", scale, unit and sign); or
2. it's an ISO date, or a year, that the digest states as provenance (a period end, a filing
   date, a deadline, an as-of date); or
3. it appears in a verbatim filing quote the digest carries (its accession and offsets are its
   source); or
4. it's part of a name the digest gives: a figure's label ("Distance from 52-week high"), the
   company's name, its industry or a peer's name.

`linked(text, digest)` names the claims a piece of prose uses, so each section lists its claims.
"""

from collections.abc import Callable
from datetime import date

from glint.contracts.research import Claim
from glint.llm.grounding import Figure as Written
from glint.llm.grounding import figures as read_figures
from glint.research.digest import Digest, Figure
from glint.user.db import new_id


def to_claim(f: Figure, build_id: str, claim_id: str) -> Claim:
    assert f.value is not None
    return Claim(
        id=claim_id,
        key=f.key,
        value=f.value,
        unit=f.unit,
        source_kind=f.source_kind,
        source_id=f.source_id,
        basis=f.basis,
        period_end=f.period_end,
        accession=f.accession,
        filed=f.filed,
        build_id=build_id,
    )


def claims_from_digest(digest: Digest, make_id: Callable[[], str] = new_id) -> list[Claim]:
    """One claim per figure with a value, in the digest's reading order."""
    return [
        to_claim(f, digest.build_id, make_id()) for f in digest.figures() if f.value is not None
    ]


def _written(text: str) -> list[Written]:
    return [t for t in read_figures(text) if not isinstance(t, str)]


def _index(digest: Digest) -> dict[str, list[tuple[Written, str]]]:
    """Each claim's displayed figure, by digits: {digits: [(figure, claim key)]}."""
    out: dict[str, list[tuple[Written, str]]] = {}
    for f in digest.figures():
        if f.value is None:
            continue
        for w in _written(f.display):
            out.setdefault(str(w.value), []).append((w, f.key))
    return out


def _provenance(digest: Digest) -> tuple[set[str], set[str]]:
    dates: set[date] = digest.dates()
    return {d.isoformat() for d in dates}, {str(d.year) for d in dates}


def _quoted(digest: Digest) -> dict[str, list[Written]]:
    """Figures in verbatim quotes and in figure names (labels name things; they aren't values)."""
    out: dict[str, list[Written]] = {}
    texts = [q.text for q in digest.quotes()]
    texts += [f.label for f in digest.figures()]
    texts += [s.label for s in digest.history]
    c = digest.company
    texts += [t for t in (c.name, c.display_name, c.sic_description) if t]
    if digest.valuation.comps is not None:
        texts += [p.display_name for p in digest.valuation.comps.peers if p.display_name]
    for text in texts:
        for w in _written(text):
            out.setdefault(str(w.value), []).append(w)
    return out


def unresolved(text: str, digest: Digest) -> list[str]:
    """The figures in `text` that resolve to nothing in the digest (empty: all resolve)."""
    claims, quoted = _index(digest), _quoted(digest)
    iso, years = _provenance(digest)
    bad: list[str] = []
    for tok in read_figures(text):
        if isinstance(tok, str):  # an ISO date
            if tok not in iso:
                bad.append(tok)
            continue
        digits = str(tok.value)
        if any(tok.matches(w) for w, _ in claims.get(digits, [])):
            continue
        if any(tok.matches(w) for w in quoted.get(digits, [])):
            continue
        if tok.text.isdigit() and len(tok.text) == 4 and tok.text in years:
            continue
        bad.append(tok.text)
    return bad


def linked(text: str, digest: Digest) -> list[str]:
    """Keys of the claims whose displayed figure appears in `text`, in first-use order."""
    claims = _index(digest)
    keys: list[str] = []
    for tok in read_figures(text):
        if isinstance(tok, str):
            continue
        for w, key in claims.get(str(tok.value), []):
            if tok.matches(w) and key not in keys:
                keys.append(key)
    return keys
