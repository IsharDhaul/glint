"""Sector, kind and filer flags (WT-01 step 5). Rules come from config, never from code.

- sector: SIC → Glint sector via config/sectors.yaml (narrowest matching range wins), then
  config/sector_overrides.yaml by ticker.
- kind: `spac` / `fund` by SIC (sectors.yaml `kinds`); a blank-SIC registrant is a `fund` if its
  entityType or recent forms say so (`fund_entity_types` / `fund_forms`); `shell` only by override
  (bulk SEC data has no shell signal); `operating` otherwise.
- is_reit: the matching sectors.yaml range says `is_reit: true` (SIC 6798).
- is_foreign_filer: the latest annual report is a 20-F or 40-F.
"""

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

from glint.contracts.enums import Kind, Sector
from glint.core.errors import ContractError
from glint.core.settings import REPO_ROOT
from glint.universe.submissions import FOREIGN_ANNUAL_FORMS, SubmissionRecord

SECTORS_PATH = REPO_ROOT / "config" / "sectors.yaml"
OVERRIDES_PATH = REPO_ROOT / "config" / "sector_overrides.yaml"


@dataclass(frozen=True)
class SicRange:
    lo: int
    hi: int
    sector: Sector
    is_reit: bool

    @property
    def width(self) -> int:
        return self.hi - self.lo


class Override(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    ticker: str
    sector: Sector | None = None
    kind: Kind | None = None
    reason: str = Field(min_length=1)

    @model_validator(mode="after")
    def _something(self) -> "Override":
        if self.sector is None and self.kind is None:
            raise ValueError(f"override for {self.ticker} sets neither sector nor kind")
        return self


@dataclass(frozen=True)
class Rules:
    ranges: list[SicRange]
    default_sector: Sector
    kind_by_sic: dict[int, Kind]
    fund_entity_types: frozenset[str]
    fund_forms: frozenset[str]
    overrides: dict[str, Override]


def load_rules(sectors_path: Path = SECTORS_PATH, overrides_path: Path = OVERRIDES_PATH) -> Rules:
    doc: dict[str, Any] = yaml.safe_load(sectors_path.read_text())
    ranges = [
        SicRange(int(lo), int(hi), Sector(r["sector"]), bool(r.get("is_reit", False)))
        for r in doc["ranges"]
        for lo, hi in r["sic"]
    ]
    kind_by_sic = {int(sic): Kind(k["kind"]) for k in doc.get("kinds", []) for sic in k["sic"]}
    overrides_doc: dict[str, Any] = yaml.safe_load(overrides_path.read_text()) or {}
    raw_overrides: list[dict[str, Any]] = overrides_doc.get("overrides") or []
    overrides: dict[str, Override] = {}
    for item in raw_overrides:
        o = Override.model_validate(item)
        if o.ticker in overrides:
            raise ContractError(f"{overrides_path.name}: {o.ticker} overridden twice")
        overrides[o.ticker] = o
    return Rules(
        ranges=ranges,
        default_sector=Sector(doc.get("default", Sector.UNCLASSIFIED.value)),
        kind_by_sic=kind_by_sic,
        fund_entity_types=frozenset(doc.get("fund_entity_types", [])),
        fund_forms=frozenset(doc.get("fund_forms", [])),
        overrides=overrides,
    )


def sic_range(sic: int | None, rules: Rules) -> SicRange | None:
    """The narrowest configured range containing `sic` (ties: first listed)."""
    if sic is None:
        return None
    hits = [r for r in rules.ranges if r.lo <= sic <= r.hi]
    return min(hits, key=lambda r: r.width) if hits else None


@dataclass(frozen=True)
class Classification:
    sector: Sector
    kind: Kind
    is_reit: bool
    is_foreign_filer: bool
    reasons: list[str]


def classify(rec: SubmissionRecord, tickers: list[str], rules: Rules) -> Classification:
    reasons: list[str] = []
    rng = sic_range(rec.sic, rules)
    sector = rng.sector if rng else rules.default_sector
    is_reit = bool(rng and rng.is_reit)

    if rec.sic is not None and rec.sic in rules.kind_by_sic:
        kind = rules.kind_by_sic[rec.sic]
        reasons.append(f"kind {kind.value}: SIC {rec.sic}")
    elif rec.sic is None and (
        (rec.entity_type or "") in rules.fund_entity_types or rec.recent_forms & rules.fund_forms
    ):
        kind = Kind.FUND
        reasons.append("kind fund: blank SIC with investment-company entity type or forms")
    else:
        kind = Kind.OPERATING

    override = next((rules.overrides[t] for t in tickers if t in rules.overrides), None)
    if override is not None:
        if override.sector is not None:
            sector = override.sector
            reasons.append(f"sector override: {override.reason}")
        if override.kind is not None:
            kind = override.kind
            reasons.append(f"kind override: {override.reason}")

    is_foreign = rec.last_annual is not None and rec.last_annual.form in FOREIGN_ANNUAL_FORMS
    return Classification(sector, kind, is_reit, is_foreign, reasons)
