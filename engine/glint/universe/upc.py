"""Up-C detection from a filing's cover-page facts by class (WT-01). Pure.

In an Up-C (AVEX: listed Class A + voting-only Class B, each B share paired 1:1 with an LLC unit
exchangeable into Class A), the public company owns part of an operating LLC and consolidates
it, recording the rest as a noncontrolling interest. Its EPS and diluted share count cover the
listed class only, but every cover-page common class is an economic share (directly, or through
its paired unit), so market cap should count them all, priced at the listed class.

Rule (thresholds in config/sectors.yaml `up_c`): the filing reports 2+ common classes on its
cover page, and one class of at least `min_class_share` of the total has a share of the total
within `nci_tolerance` of a NCI ownership percentage the same filing tags
(`MinorityInterestOwnershipPercentageByNoncontrollingOwners`, latest date). AVEX: Class B
57,571,367 of 114,041,700 = 50.5%, tagged NCI 50.5%. An ordinary dual-class company (GOOGL, META,
BRK) tags no NCI percentage that matches a class. The minimum share drops coincidences with tiny
classes (ALIT, AMH, CHCI); 4% keeps PTLO (Class B 4.5%, NCI tagged on that class). Domestic filers
only: the caller passes covers from 10-K/10-Q filings.
"""

from dataclasses import dataclass
from datetime import date

from pydantic import BaseModel, ConfigDict, Field

from glint.ingest.sec.covers import Cover

_NOT_COMMON = ("Treasury", "Preferred", "Warrant", "Adr", "DepositaryShares")


class UpCRule(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    nci_tolerance: float = Field(gt=0, lt=1)
    min_class_share: float = Field(ge=0, lt=1)


@dataclass(frozen=True)
class UpC:
    economic_shares: float  # sum of the cover-page common classes
    as_of: date  # cover-page date
    accn: str
    filed: date
    evidence: str


def _label(member: str | None) -> str:
    if member is None:
        return "undimensioned"
    local = member.split(":")[-1]
    return local.removesuffix("Member")


def common_classes(cover: Cover) -> dict[str | None, float]:
    """Common classes on the cover page. With 2+ class members, an undimensioned count is a
    total (or a duplicate) and is left out; with one member it counts as another class."""
    by_member: dict[str | None, float] = {}
    for c in cover.classes:
        if c.member is not None and any(word in c.member for word in _NOT_COMMON):
            continue
        by_member[c.member] = max(c.shares, by_member.get(c.member, 0.0))
    members = [m for m in by_member if m is not None]
    if len(members) >= 2:
        by_member.pop(None, None)
    return by_member


def detect_up_c(cover: Cover, rule: UpCRule) -> UpC | None:
    classes = common_classes(cover)
    total = sum(classes.values())
    if len(classes) < 2 or total <= 0 or not cover.nci:
        return None
    latest = max(n.end for n in cover.nci)
    tagged = [n.value for n in cover.nci if n.end == latest and 0 < n.value < 1]
    candidates = [
        (abs(v - shares / total), member, shares, v)
        for v in tagged
        for member, shares in classes.items()
        if shares / total >= rule.min_class_share
    ]
    if not candidates:
        return None
    gap, member, shares, nci = min(candidates, key=lambda x: (x[0], str(x[1])))
    if gap > rule.nci_tolerance:
        return None
    as_of = max(c.as_of for c in cover.classes if c.member in classes)
    parts = " + ".join(f"{_label(m)} {v:,.0f}" for m, v in classes.items())
    evidence = (
        f"{cover.form} {cover.accn}: cover page {parts} = {total:,.0f} shares at {as_of}; "
        f"{_label(member)} is {shares / total:.1%} of the total and the filing tags NCI ownership "
        f"{nci:.1%} at {latest} (MinorityInterestOwnershipPercentageByNoncontrollingOwners)"
    )
    return UpC(total, as_of, cover.accn, cover.filed, evidence)
