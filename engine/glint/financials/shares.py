"""Share count for market cap (§4.3 rule 11). Pure.

Priority per date: dei:EntityCommonStockSharesOutstanding (cover page), then
us-gaap:CommonStockSharesOutstanding; the latest date wins. If there's none, or it's older than
the latest diluted weighted-average count by more than `stale_days`, the diluted count is used,
flagged `derived`. Multi-class totals are WT-01/WT-06's (config/share_classes.yaml).
"""

from collections.abc import Mapping
from datetime import date

from glint.contracts.enums import LineItem
from glint.financials.instants import latest
from glint.financials.periods import Period
from glint.financials.select import Value


def share_count(
    shares: Mapping[date, Value],
    diluted: Mapping[date, Value],
    stale_days: int,
) -> Value | None:
    """The share count to use, dated by `period.end` (`shares_as_of`)."""
    current = latest(shares)
    dil = latest(diluted)
    if dil is None or (
        current is not None and (dil.period.end - current.period.end).days <= stale_days
    ):
        return current
    return Value(
        item=LineItem.SHARES_OUTSTANDING,
        period=Period(end=dil.period.end),
        value=dil.value,
        unit=dil.unit,
        source_tag=None,
        source_accn=dil.source_accn,
        filed=dil.filed,
        first_filed_value=dil.first_filed_value,
        first_filed_date=dil.first_filed_date,
        derived=True,
        inputs=(f"diluted_shares ({dil.source_tag or 'derived'}) {dil.period.label()}",),
    )
