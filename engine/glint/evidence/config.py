"""`config/evidence.yaml`: which filings count, the close, press-release markers (principle 8)."""

from datetime import time
from functools import cache
from pathlib import Path
from zoneinfo import ZoneInfo

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator

from glint.core.settings import REPO_ROOT

EVIDENCE_CONFIG = REPO_ROOT / "config" / "evidence.yaml"


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class FilingRules(_Model):
    periodic_forms: tuple[str, ...] = Field(min_length=1)
    current_forms: tuple[str, ...] = Field(min_length=1)
    current_items: tuple[str, ...] = Field(min_length=1)
    annual_forms: tuple[str, ...] = Field(min_length=1)


class AvailabilityRules(_Model):
    timezone: str
    close: time

    @field_validator("timezone")
    @classmethod
    def _zone(cls, v: str) -> str:
        ZoneInfo(v)  # raises on an unknown zone
        return v

    @property
    def zone(self) -> ZoneInfo:
        return ZoneInfo(self.timezone)


class PressReleaseRules(_Model):
    opening_chars: int = Field(gt=0)
    markers: tuple[str, ...] = Field(min_length=1)


class GuidanceRules(_Model):
    layout_cell_chars: int = Field(gt=0)
    max_unit_chars: int = Field(gt=0)
    max_units: int = Field(gt=0)


class EvidenceConfig(_Model):
    version: int
    filings: FilingRules
    availability: AvailabilityRules
    press_release: PressReleaseRules
    guidance: GuidanceRules


@cache
def load_config(path: Path = EVIDENCE_CONFIG) -> EvidenceConfig:
    return EvidenceConfig.model_validate(yaml.safe_load(path.read_bytes()))
