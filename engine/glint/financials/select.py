"""Dedupe and tag precedence (§4.3 rules 3, 4, 10): one value per (line item, period).

Pure. The same fact appears in many filings; the current view keeps the latest-filed value and
remembers the earliest. Per period, the highest-priority tag with a value wins; alternative tags
are never summed (only a line item's configured `sum_groups` add *distinct* components).
"""

import re
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date

from glint.contracts.enums import LineItem, PeriodKind, Taxonomy
from glint.financials.concepts import Concept, ConceptMap, DurationClass, UnitKind
from glint.financials.facts import Fact
from glint.financials.periods import Period, classify, period_of

_ISO_CURRENCY = re.compile(r"^[A-Z]{3}$")


@dataclass(frozen=True, slots=True)
class Value:
    """One normalized number for a line item and period, with where it came from."""

    item: LineItem
    period: Period
    value: float
    unit: str
    source_tag: str | None  # None when derived
    source_accn: str | None
    filed: date
    first_filed_value: float | None
    first_filed_date: date | None
    derived: bool  # built by a rule-9 derivation or from sum-group components (DERIVED_INPUT)
    inputs: tuple[str, ...] = ()  # what a derived value was built from (for --sources)
    quarter_derived: bool = False  # a quarter computed from year-to-date values (§4.3 rule 5)
    lineage: str | None = None  # the tags behind the value; None = just `source_tag`

    @property
    def tag_key(self) -> str:
        """What the value is made of. Only values with the same key are subtracted: a Q4 from
        an FY under one tag and a 9M under another would mix alternative tags (rule 4)."""
        return self.lineage if self.lineage is not None else (self.source_tag or "")


@dataclass
class Rejections:
    """Facts dropped before selection, counted by reason."""

    counts: Counter[str] = field(default_factory=Counter[str])

    def add(self, reason: str) -> None:
        self.counts[reason] += 1


def is_currency(unit: str) -> bool:
    return bool(_ISO_CURRENCY.match(unit))


def company_taxonomy(facts: Iterable[Fact], concepts: ConceptMap) -> Taxonomy:
    """us-gaap or ifrs-full: whichever has more mapped facts (ties go to us-gaap)."""
    counts: Counter[Taxonomy] = Counter()
    for f in facts:
        if f.taxonomy is not Taxonomy.DEI and (f.taxonomy, f.tag) in concepts.tag_index:
            counts[f.taxonomy] += 1
    if counts[Taxonomy.IFRS_FULL] > counts[Taxonomy.US_GAAP]:
        return Taxonomy.IFRS_FULL
    return Taxonomy.US_GAAP


def reporting_currency(facts: Iterable[Fact], concepts: ConceptMap) -> str | None:
    """The most common currency on revenue facts (§4.3 rule 10); else on any monetary fact."""
    revenue: Counter[str] = Counter()
    monetary: Counter[str] = Counter()
    for f in facts:
        if not is_currency(f.unit):
            continue
        item = concepts.tag_index.get((f.taxonomy, f.tag))
        if item is None:
            continue
        monetary[f.unit] += 1
        if item is LineItem.REVENUE:
            revenue[f.unit] += 1
    for counts in (revenue, monetary):
        if counts:
            # Most common; ties broken alphabetically so the choice is deterministic.
            return min(counts, key=lambda u: (-counts[u], u))
    return None


def expected_unit(concept: Concept, currency: str | None) -> str | None:
    match concept.unit:
        case UnitKind.CURRENCY:
            return currency
        case UnitKind.PER_SHARE:
            return f"{currency}/shares" if currency else None
        case UnitKind.SHARES:
            return "shares"


def usable_facts(
    facts: Iterable[Fact],
    concepts: ConceptMap,
    taxonomy: Taxonomy,
    currency: str | None,
    rejections: Rejections,
) -> dict[LineItem, list[Fact]]:
    """Facts that may feed a line item: right form, taxonomy, unit and period kind."""
    out: dict[LineItem, list[Fact]] = defaultdict(list)
    for f in facts:
        item = concepts.tag_index.get((f.taxonomy, f.tag))
        if item is None:
            continue
        if f.taxonomy not in (taxonomy, Taxonomy.DEI):
            rejections.add("other_taxonomy")
            continue
        if f.form not in concepts.forms:
            rejections.add("form")
            continue
        concept = concepts[item]
        if f.unit != expected_unit(concept, currency):
            rejections.add("unit")
            continue
        if concept.unit is UnitKind.SHARES and f.val <= 0:
            # Multi-class and preferred-only filers tag 0 undimensioned; never a count.
            rejections.add("nonpositive_shares")
            continue
        if (concept.kind is PeriodKind.INSTANT) != (f.start is None):
            rejections.add("period_kind")
            continue
        if classify(period_of(f), concepts.durations) is DurationClass.OTHER:
            rejections.add("duration_length")
            continue
        out[item].append(f)
    return dict(out)


@dataclass(frozen=True, slots=True)
class _TagValue:
    tag: str
    latest: Fact
    first: Fact


def _dedupe(facts: Iterable[Fact]) -> dict[tuple[Period, str], _TagValue]:
    """Per (period, tag): latest-filed fact is the value, earliest-filed is the first value."""
    groups: dict[tuple[Period, str], list[Fact]] = defaultdict(list)
    for f in facts:
        groups[(period_of(f), f.tag)].append(f)
    out: dict[tuple[Period, str], _TagValue] = {}
    for key, fs in groups.items():
        fs.sort(key=lambda f: (f.filed, f.accn, f.val))
        out[key] = _TagValue(tag=key[1], latest=fs[-1], first=fs[0])
    return out


def _from_tag(item: LineItem, period: Period, tv: _TagValue) -> Value:
    return Value(
        item=item,
        period=period,
        value=tv.latest.val,
        unit=tv.latest.unit,
        source_tag=tv.tag,
        source_accn=tv.latest.accn,
        filed=tv.latest.filed,
        first_filed_value=tv.first.val,
        first_filed_date=tv.first.filed,
        derived=False,
    )


def _from_groups(item: LineItem, period: Period, parts: list[_TagValue]) -> Value:
    latest = max(parts, key=lambda p: (p.latest.filed, p.latest.accn))
    return Value(
        item=item,
        period=period,
        value=sum(p.latest.val for p in parts),
        unit=latest.latest.unit,
        source_tag=None,
        source_accn=latest.latest.accn,
        filed=latest.latest.filed,
        first_filed_value=sum(p.first.val for p in parts),
        first_filed_date=max(p.first.filed for p in parts),
        derived=True,
        inputs=tuple(p.tag for p in parts),
        lineage="+".join(sorted(p.tag for p in parts)),
    )


def select_item(concept: Concept, taxonomy: Taxonomy, facts: Iterable[Fact]) -> dict[Period, Value]:
    """One value per period for one line item, by tag precedence."""
    deduped = _dedupe(facts)
    periods = sorted({p for p, _ in deduped})
    priority = [tag for _, tag in concept.tags_for(taxonomy)]
    totals = [t for t in priority if t in concept.total_tags]
    groups = {
        name: [t for t in group if t in priority] for name, group in concept.sum_groups.items()
    }
    out: dict[Period, Value] = {}
    for period in periods:
        chosen = next((deduped[(period, t)] for t in totals if (period, t) in deduped), None)
        if chosen is not None:
            out[period] = _from_tag(concept.item, period, chosen)
            continue
        hits = {
            name: hit
            for name, group in groups.items()
            if (hit := next((deduped[(period, t)] for t in group if (period, t) in deduped), None))
        }
        if hits and concept.sum_requires <= hits.keys():
            out[period] = _from_groups(concept.item, period, list(hits.values()))
    return out


Alternatives = Mapping[Period, Mapping[str, Value]]


def select_alternatives(
    concept: Concept, taxonomy: Taxonomy, facts: Iterable[Fact]
) -> Alternatives:
    """Every total tag's value per period, not just the winning one. Used only to subtract like
    from like: when FY and 9M won under different tags, the same tag may be filed for both."""
    deduped = _dedupe(facts)
    totals = {t for _, t in concept.tags_for(taxonomy)} & concept.total_tags
    out: dict[Period, dict[str, Value]] = {}
    for (period, tag), tv in deduped.items():
        if tag in totals:
            out.setdefault(period, {})[tag] = _from_tag(concept.item, period, tv)
    return out


def as_lineage(v: Value, key: str, alternatives: Alternatives) -> Value | None:
    """`v`, or the same period's value under tag `key`, or None."""
    return v if v.tag_key == key else alternatives.get(v.period, {}).get(key)


def select_group(
    concept: Concept, taxonomy: Taxonomy, facts: Iterable[Fact], group: str
) -> dict[Period, Value]:
    """One sum-group component on its own: per period, the first tag in the group with a value."""
    return select_tags(concept, taxonomy, facts, concept.sum_groups.get(group, ()))


def select_tags(
    concept: Concept, taxonomy: Taxonomy, facts: Iterable[Fact], wanted: Iterable[str]
) -> dict[Period, Value]:
    """Per period, the first of `wanted` (in order) with a value, under its own tag."""
    deduped = _dedupe(facts)
    allowed = {tag for _, tag in concept.tags_for(taxonomy)}
    tags = [t for t in wanted if t in allowed]
    out: dict[Period, Value] = {}
    for period in sorted({p for p, _ in deduped}):
        hit = next((deduped[(period, t)] for t in tags if (period, t) in deduped), None)
        if hit is not None:
            out[period] = _from_tag(concept.item, period, hit)
    return out


def select_all(
    usable: Mapping[LineItem, list[Fact]], concepts: ConceptMap, taxonomy: Taxonomy
) -> dict[LineItem, dict[Period, Value]]:
    return {
        item: select_item(concepts[item], taxonomy, facts) for item, facts in sorted(usable.items())
    }
