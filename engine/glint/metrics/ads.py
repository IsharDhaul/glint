"""ADS-priced companies (WT-56, `config/share_classes.yaml` `ads_priced`).

A company that files 10-K/10-Q but lists American Depositary Shares has a US price per ADS, while
its cover counts ordinary shares: price x count overstates its market cap by the number of ordinary
shares one ADS represents (AKTX $1.26 trillion, ONC $652 billion on the 4 Dec 2026 build). The
frame gets `ads_ratio` (ordinary shares per ADS, null for everyone else) and `ads_accn` (the filing
whose cover says so); `prices.shares_in` divides the count by the ratio and the note says why.
"""

from collections.abc import Mapping

import polars as pl

from glint.universe.listed_classes import AdsPriced, load_ads_priced


def with_ads_ratio(
    frame: pl.DataFrame, entries: Mapping[str, AdsPriced] | None = None
) -> pl.DataFrame:
    entries = load_ads_priced() if entries is None else entries
    table = pl.DataFrame(
        {
            "cik": list(entries),
            "ads_ratio": [float(e.ordinary_per_ads) for e in entries.values()],
            "ads_accn": [e.accn for e in entries.values()],
        },
        schema={"cik": pl.String, "ads_ratio": pl.Float64, "ads_accn": pl.String},
    )
    return frame.join(table, on="cik", how="left")
