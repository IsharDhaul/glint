"""Per-company facts profile from facts_raw (WT-01 step 5): has_facts, taxonomy, currency.

- has_facts: the CIK has at least one us-gaap or ifrs-full fact in facts_raw (whitelisted tags).
- taxonomy: whichever of us-gaap / ifrs-full holds more revenue facts (ties → us-gaap).
- reporting_currency: the most common ISO currency unit on revenue facts in that taxonomy.
Revenue tags come from concepts.yaml's `revenue` line item. A company with financial facts but no
revenue facts (pre-revenue, or revenue under an untracked tag) falls back to all its monetary
facts; `basis` says which was used.
"""

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

import duckdb
import yaml

from glint.core.settings import REPO_ROOT

CONCEPTS_PATH = REPO_ROOT / "config" / "concepts.yaml"
Basis = Literal["revenue", "all facts"]


@dataclass(frozen=True)
class FactsProfile:
    has_facts: bool
    taxonomy: str | None
    reporting_currency: str | None
    basis: Basis | None = None


def revenue_tags(concepts_path: Path = CONCEPTS_PATH) -> list[tuple[str, str]]:
    doc: dict[str, Any] = yaml.safe_load(concepts_path.read_text())
    tags: dict[str, list[str]] = doc["line_items"]["revenue"]["tags"]
    return [(tax, tag) for tax, names in tags.items() for tag in names]


# Most-used taxonomy (ties → us-gaap), then its most-used ISO currency unit (ties → alphabetical).
_PROFILE_SQL = """
    WITH src AS (
        SELECT f.cik, f.taxonomy, f.unit FROM {source}
        WHERE f.taxonomy IN ('us-gaap', 'ifrs-full') AND regexp_matches(f.unit, '^[A-Z]{{3}}$')
    ),
    tax AS (
        SELECT cik, taxonomy,
               row_number() OVER (PARTITION BY cik
                   ORDER BY count(*) DESC, taxonomy = 'us-gaap' DESC) rk
        FROM src GROUP BY cik, taxonomy
    ),
    cur AS (
        SELECT src.cik, src.unit,
               row_number() OVER (PARTITION BY src.cik ORDER BY count(*) DESC, src.unit) rk
        FROM src JOIN tax ON src.cik = tax.cik AND src.taxonomy = tax.taxonomy AND tax.rk = 1
        GROUP BY src.cik, src.unit
    )
    SELECT tax.cik, tax.taxonomy, cur.unit
    FROM tax JOIN cur ON tax.cik = cur.cik AND cur.rk = 1
    WHERE tax.rk = 1
"""
_SOURCES: tuple[tuple[str, Basis], ...] = (
    ("f JOIN rev_tags r ON f.taxonomy = r.taxonomy AND f.tag = r.tag", "revenue"),
    ("f", "all facts"),
)


def facts_profiles(facts_dir: Path, tags: list[tuple[str, str]]) -> dict[str, FactsProfile]:
    if not any(facts_dir.glob("*/*.parquet")):
        return {}  # no company had kept facts: every CIK gets has_facts=false
    con = duckdb.connect()
    glob = str(facts_dir / "*" / "*.parquet").replace("'", "''")
    # Views can't take bound parameters; the path is ours (a local folder), quoted above.
    con.execute(
        "CREATE VIEW f AS SELECT cik, taxonomy, tag, unit "
        f"FROM read_parquet('{glob}', hive_partitioning=true)"
    )
    con.execute("CREATE TABLE rev_tags(taxonomy VARCHAR, tag VARCHAR)")
    con.executemany("INSERT INTO rev_tags VALUES (?, ?)", tags)
    has = con.execute(
        "SELECT DISTINCT cik FROM f WHERE taxonomy IN ('us-gaap', 'ifrs-full')"
    ).fetchall()
    out = {cik: FactsProfile(True, None, None) for (cik,) in has}
    for source, basis in _SOURCES:
        for cik, taxonomy, unit in con.execute(_PROFILE_SQL.format(source=source)).fetchall():
            if out[cik].taxonomy is None:
                out[cik] = FactsProfile(True, taxonomy, unit, basis)
    return out
