"""Company-level fallbacks (§4.3 rule 9): a line a company doesn't file, derived for its whole
series. Pure.

Some income statements go from revenue and costs straight to income before taxes, with no
operating-income line (XOM, LLY, IBM, PFE). For those, `operating_income` is EBIT as pretax
income + interest expense, both from the filing, and every value is `derived=True` (so each
metric that reads it carries DERIVED_INPUT).

The choice is per company, never per period, and fails closed:
- The anchor is the company's latest fiscal year across every flow it files (not one input's).
  A company with a tagged value ending on that date keeps its tags, all of them.
- Otherwise every input must cover that year. The derivation then replaces the whole series, and
  older tagged values are set aside, so one TTM sum or year-on-year change never mixes two
  definitions.
- One lineage: a period is derived only where each input comes from the same tag as in the
  anchor year (a filer that moved from one pretax tag to another gets the shorter series, not a
  mixed one). A negative value of a `nonnegative` input (a sign error in the filing) is never used.
- Unknown sector, a sector in `not_for` (banks, insurers, capital markets: interest is their cost
  of business) or a taxonomy outside `taxonomies` (IFRS `FinanceCosts` is broader than interest
  expense): no fallback. A period missing an input stays missing.
"""

from datetime import date

from glint.contracts.enums import LineItem, PeriodKind, Sector, Taxonomy
from glint.financials.concepts import CompanyFallback, ConceptMap, DurationClass
from glint.financials.derive import SelectedItems, combine
from glint.financials.periods import Period
from glint.financials.select import Value


def _is_year(p: Period, concepts: ConceptMap) -> bool:
    return not p.is_instant and concepts.durations.classify(p.days) is DurationClass.FISCAL_YEAR


def latest_fiscal_year_end(selected: SelectedItems, concepts: ConceptMap) -> date | None:
    """The latest fiscal-year end among every duration item the company files."""
    ends = [
        p.end
        for item, values in selected.items()
        if concepts[item].kind is PeriodKind.DURATION
        for p in values
        if _is_year(p, concepts)
    ]
    return max(ends, default=None)


def _year_ending(values: dict[Period, Value], end: date, concepts: ConceptMap) -> Period | None:
    return next((p for p in values if p.end == end and _is_year(p, concepts)), None)


def _usable(v: Value, item: LineItem, concepts: ConceptMap) -> bool:
    return not (concepts[item].nonnegative and v.value < 0)


def _derive(
    item: LineItem, rule: CompanyFallback, selected: SelectedItems, concepts: ConceptMap, end: date
) -> dict[Period, Value]:
    """The derivation over every period in the anchor year's lineage; empty if the anchor year
    itself can't be derived."""
    deps = rule.derive.inputs
    anchors = [_year_ending(selected.get(d, {}), end, concepts) for d in deps]
    if any(a is None for a in anchors):
        return {}
    lineage = {d: selected[d][a].tag_key for d, a in zip(deps, anchors, strict=True) if a}
    periods = set(selected[deps[0]]).intersection(*(selected[d] for d in deps[1:]))
    out: dict[Period, Value] = {}
    for p in sorted(periods):
        vals = {d: selected[d][p] for d in deps}
        if all(v.tag_key == lineage[d] and _usable(v, d, concepts) for d, v in vals.items()):
            out[p] = combine(item, p, [(s, vals[d]) for s, d in rule.derive.terms])
    if not any(p.end == end and _is_year(p, concepts) for p in out):
        return {}
    return out


def apply_company_fallbacks(
    selected: SelectedItems,
    concepts: ConceptMap,
    sector: Sector | None,
    taxonomy: Taxonomy | None = None,
) -> tuple[SelectedItems, list[str]]:
    """`selected` with each `company_fallback` applied where the company qualifies, and one
    warning per item replaced (for the financials report)."""
    out: SelectedItems = dict(selected)
    warnings: list[str] = []
    for item, concept in concepts.concepts.items():
        rule = concept.company_fallback
        if rule is None or sector is None or sector in rule.not_for:
            continue  # fails closed: an unknown sector could be a bank
        if taxonomy not in rule.taxonomies:
            continue
        end = latest_fiscal_year_end(out, concepts)
        tagged = out.get(item, {})
        if end is None or _year_ending(tagged, end, concepts) is not None:
            continue  # nothing to anchor on, or the company files the line for its latest year
        derived = _derive(item, rule, out, concepts, end)
        if not derived:
            continue  # an input doesn't cover the latest year: leave it missing
        out[item] = derived
        warnings.append(
            f"{item.value}: not filed for the fiscal year to {end.isoformat()}; "
            f"{rule.derive} used for {len(derived)} periods ({len(tagged)} tagged set aside)"
        )
    return out, warnings
