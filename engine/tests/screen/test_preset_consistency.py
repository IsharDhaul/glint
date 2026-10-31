"""WT-10 consistency: the 12 presets of SPEC §2.8 exist, validate, use only live P0 metrics,
run on the synthetic build, and never claim returns."""

import json
import re
from pathlib import Path

import duckdb
import pytest

from glint.contracts.enums import MetricStatus, Priority
from glint.contracts.metrics import MetricRegistry, load_registry
from glint.contracts.screen import Screen
from glint.screen.engine import run_screen
from glint.screen.presets import PRESETS_DIR, load_presets

SPEC_PRESETS = {
    "magic-formula",
    "piotroski-value",
    "quality-compounders",
    "qarp",
    "net-nets",
    "shareholder-yield",
    "cash-rich-smallcaps",
    "margin-inflection",
    "rule-of-40",
    "dividend-durability",
    "dilution-watch",
    "accruals-risk",
}
RETURNS_LANGUAGE = re.compile(r"outperform|beat the market|returns of", re.IGNORECASE)


def metric_refs(screen: Screen, registry: MetricRegistry) -> set[str]:
    """Every registry metric a screen filters, ranks, sorts or shows."""
    refs = {c.metric for c in screen.filters.conditions()} | set(screen.columns)
    if screen.rank is not None:
        refs |= {f.metric for f in screen.rank.factors}
    if screen.sort is not None:
        refs.add(screen.sort.by)
    return {r for r in refs if registry.get(r) is not None}


def test_exactly_the_spec_presets() -> None:
    assert {p.stem for p in PRESETS_DIR.glob("*.json")} == SPEC_PRESETS


def test_every_preset_metric_exists_is_live_and_p0() -> None:
    registry = load_registry()  # real statuses
    for pid, preset in load_presets(registry).items():
        refs = metric_refs(preset.screen, registry)
        filtered = {c.metric for c in preset.screen.filters.conditions()}
        assert filtered <= refs, f"{pid}: unknown filter metric {filtered - refs}"
        for ref in refs:
            m = registry.get(ref)
            assert m is not None
            assert m.status is MetricStatus.LIVE, f"{pid}: {ref} is not live"
            assert m.priority is Priority.P0, f"{pid}: {ref} is not P0"


def test_every_preset_has_source_and_how_to_read() -> None:
    for pid, p in load_presets().items():
        assert p.summary.strip() and p.source.strip(), pid
        assert len(p.how_to_read) >= 200, f"{pid}: how_to_read should say what it finds and misses"


@pytest.mark.parametrize("path", sorted(PRESETS_DIR.glob("*.json")), ids=lambda p: p.stem)
def test_no_returns_language(path: Path) -> None:
    assert not RETURNS_LANGUAGE.search(path.read_text()), path.name


def test_glints_differences_from_source_are_stated() -> None:
    presets = load_presets()
    assert "debt paydown" in presets["shareholder-yield"].how_to_read
    assert "debt paydown" in presets["shareholder-yield"].source
    assert "net-nets" in presets and "few" in presets["net-nets"].summary.lower()


@pytest.mark.parametrize("preset_id", sorted(SPEC_PRESETS))
def test_every_preset_runs_on_synthetic(
    preset_id: str, synthetic_db: Path, live_registry: MetricRegistry
) -> None:
    preset = load_presets(live_registry)[preset_id]
    with duckdb.connect(str(synthetic_db), read_only=True) as con:
        r = run_screen(con, preset.screen, live_registry).response
    assert r.total <= r.universe_count
    assert r.warnings == []
    json.dumps(r.model_dump(mode="json"))  # serialises as the API would send it
