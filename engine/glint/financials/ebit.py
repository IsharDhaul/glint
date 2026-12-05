"""Company-level fallbacks (§4.3 rule 9): a line a company doesn't file, derived for its whole
series. Pure.

Some income statements go from revenue and costs straight to income before taxes, with no
operating-income line (XOM, LLY, IBM, PFE). For those, `operating_income` is EBIT as pretax
income + interest expense, both from the filing, and every value is `derived=True` (so each
metric that reads it carries DERIVED_INPUT).

The choice is per company, never per period. A company whose latest fiscal year has no tagged
value uses the derivation for every period it can be computed, and its older tagged values are
set aside, so one TTM sum or one year-on-year change never mixes two definitions. A company
that tags the line for its latest fiscal year keeps its tags, untouched. Sectors in the
concept's `not_for` list (banks, insurers, capital markets: interest is their cost of business,
not a financing cost) never get the fallback. A period missing either input stays missing.
"""

from glint.contracts.enums import Sector
from glint.financials.concepts import ConceptMap, DurationClass
from glint.financials.derive import SelectedItems, combine
from glint.financials.periods import Period


def latest_fiscal_year(periods: object, concepts: ConceptMap) -> Period | None:
    """The latest fiscal-year duration among `periods`."""
    years = [
        p
        for p in periods  # type: ignore[attr-defined]
        if isinstance(p, Period)
        and not p.is_instant
        and concepts.durations.classify(p.days) is DurationClass.FISCAL_YEAR
    ]
    return max(years, default=None)


def apply_company_fallbacks(
    selected: SelectedItems, concepts: ConceptMap, sector: Sector | None
) -> tuple[SelectedItems, list[str]]:
    """`selected` with each `company_fallback` applied where the company qualifies, and one
    warning per item replaced (for the financials report)."""
    out: SelectedItems = dict(selected)
    warnings: list[str] = []
    for item, concept in concepts.concepts.items():
        rule = concept.company_fallback
        if rule is None or (sector is not None and sector in rule.not_for):
            continue
        first = out.get(rule.derive.inputs[0], {})
        latest = latest_fiscal_year(first, concepts)
        tagged = out.get(item, {})
        if latest is None or latest in tagged:
            continue  # nothing to anchor on, or the company files the line
        inputs = [out.get(dep, {}) for dep in rule.derive.inputs]
        periods = set(inputs[0]).intersection(*inputs[1:])
        derived = {
            p: combine(item, p, [(s, out[dep][p]) for s, dep in rule.derive.terms])
            for p in sorted(periods)
        }
        if latest not in derived:
            continue  # the derivation can't cover the latest year either: leave it missing
        out[item] = derived
        warnings.append(
            f"{item.value}: not filed for the fiscal year to {latest.end.isoformat()}; "
            f"{rule.derive} used for all {len(derived)} periods ({len(tagged)} tagged set aside)"
        )
    return out, warnings
