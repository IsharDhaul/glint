"""`config/filingtext.yaml`: section rules and extraction lists (principle 8)."""

import hashlib
import re
from functools import cache
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator

from glint.core.settings import REPO_ROOT

FILINGTEXT_CONFIG = REPO_ROOT / "config" / "filingtext.yaml"


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Forms(_Model):
    annual: tuple[str, ...] = Field(min_length=1)
    quarterly: tuple[str, ...] = Field(min_length=1)


class SectionRules(_Model):
    item_heading_max_chars: int = Field(gt=0)
    item_title_max_chars: int = Field(gt=0)
    min_item_sections: int = Field(gt=0)
    heading_size_ratio: float = Field(gt=1)
    heading_max_chars: int = Field(gt=0)
    furniture_min_repeats: int = Field(ge=2)


class ExhibitRules(_Model):
    opening_chars: int = Field(gt=0)
    count: tuple[str, ...] = Field(min_length=1)
    skip: tuple[str, ...]


class OneLinerRules(_Model):
    min_words: int = Field(gt=0)
    max_chars: int = Field(gt=0)
    subjects: tuple[str, ...] = Field(min_length=1)  # sentence openings naming the company
    skip: tuple[str, ...]  # regexes: sentences that aren't a business description

    @field_validator("skip")
    @classmethod
    def _compile(cls, v: tuple[str, ...]) -> tuple[str, ...]:
        for pattern in v:
            re.compile(pattern)
        return v


class RiskHeadingRules(_Model):
    max_chars: int = Field(gt=0)


class CustomerRules(_Model):
    min_percent: float = Field(gt=0, le=100)
    words: tuple[str, ...] = Field(min_length=1)
    share_verbs: tuple[str, ...] = Field(min_length=1)
    exclude: tuple[str, ...]  # regexes: sentences about customer groups, not one customer
    max_results: int = Field(gt=0)

    @field_validator("exclude")
    @classmethod
    def _compile(cls, v: tuple[str, ...]) -> tuple[str, ...]:
        for pattern in v:
            re.compile(pattern)
        return v


class ExpiryRules(_Model):
    words: tuple[str, ...] = Field(min_length=1)
    max_results: int = Field(gt=0)


class FilingTextConfig(_Model):
    forms: Forms
    sections: SectionRules
    business_items: dict[str, str]
    risk_items: dict[str, str]
    business_titles: tuple[str, ...] = Field(min_length=1)
    risk_titles: tuple[str, ...] = Field(min_length=1)
    forty_f_exhibits: ExhibitRules
    one_liner: OneLinerRules
    risk_headings: RiskHeadingRules
    customers: CustomerRules
    expiries: ExpiryRules
    keywords: tuple[str, ...] = Field(min_length=1)
    max_sentence_chars: int = Field(gt=0)
    boilerplate: tuple[str, ...]
    fingerprint: str = ""  # sha256 of the file's bytes (first 8 hex), set by the loader

    @field_validator("boilerplate")
    @classmethod
    def _regexes_compile(cls, v: tuple[str, ...]) -> tuple[str, ...]:
        for pattern in v:
            re.compile(pattern)
        return v

    @field_validator("keywords")
    @classmethod
    def _unique(cls, v: tuple[str, ...]) -> tuple[str, ...]:
        lowered = [k.lower() for k in v]
        if len(set(lowered)) != len(lowered):
            raise ValueError("keywords repeat")
        return v


@cache
def load_config(path: Path = FILINGTEXT_CONFIG) -> FilingTextConfig:
    raw = path.read_bytes()
    data = yaml.safe_load(raw)
    data["fingerprint"] = hashlib.sha256(raw).hexdigest()[:8]
    return FilingTextConfig.model_validate(data)
