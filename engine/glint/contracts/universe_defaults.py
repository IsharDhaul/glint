"""The default universe a screen starts from, from `config/thresholds.yaml` (WT-56, principle 8).

A leaf module on purpose: `contracts/screen.py` reads it while it is being defined, and the other
config loaders (`contracts/config.py`) import the API contracts, which import `screen`.
"""

from functools import cache
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field

from glint.contracts.enums import Kind
from glint.core.settings import REPO_ROOT

THRESHOLDS_PATH = REPO_ROOT / "config" / "thresholds.yaml"


class UniverseDefaults(BaseModel):
    """What a screen's universe is before anyone changes it (SPEC §2.3); `Universe` reads these."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    avg_dollar_volume_min: float | None = Field(ge=0)
    exclude_kinds: list[Kind]


@cache
def load_universe_defaults(path: Path = THRESHOLDS_PATH) -> UniverseDefaults:
    doc = yaml.safe_load(path.read_text())
    assert isinstance(doc, dict), f"{path.name}: not a mapping"
    return UniverseDefaults.model_validate(doc["universe_defaults"])
