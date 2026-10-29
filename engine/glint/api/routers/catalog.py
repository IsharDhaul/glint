"""Metrics registry, sectors and presets."""

from functools import cache

from fastapi import APIRouter

from glint.api.build import Build
from glint.api.deps import Builds, CurrentBuild
from glint.api.errors import ApiError
from glint.contracts.api import (
    ErrorCode,
    MetricsResponse,
    Preset,
    PresetListResponse,
    PresetResponse,
    PresetSummary,
    SectorCount,
    SectorsResponse,
)
from glint.contracts.enums import Sector
from glint.screen.presets import load_presets

router = APIRouter(tags=["catalog"])


@router.get("/api/metrics")
def metrics(build: CurrentBuild) -> MetricsResponse:
    """Live metrics only, in registry order (a synthetic build treats every metric as live)."""
    return MetricsResponse(build_id=build.build_id, metrics=build.registry.live())


def _sector_counts(build: Build) -> list[SectorCount]:
    counts = dict(
        build.cursor()
        .execute("SELECT sector, count(*) FROM metrics_snapshot GROUP BY sector")
        .fetchall()
    )
    return [SectorCount(sector=s, count=int(counts.get(s.value, 0))) for s in Sector]


@router.get("/api/sectors")
def sectors(build: CurrentBuild) -> SectorsResponse:
    """Every sector in enum order, with its company count in the snapshot (0 if none)."""
    return SectorsResponse(build_id=build.build_id, sectors=build.cached("sectors", _sector_counts))


@cache
def _presets() -> dict[str, Preset]:
    """Presets are config, not build data: loaded (and validated) once per process."""
    return load_presets()


@router.get("/api/presets")
def presets(builds: Builds) -> PresetListResponse:
    summaries = [
        PresetSummary(id=p.id, name=p.name, summary=p.summary) for p in _presets().values()
    ]
    return PresetListResponse(build_id=builds.build_id(), presets=summaries)


@router.get("/api/presets/{preset_id}")
def preset(preset_id: str, builds: Builds) -> PresetResponse:
    """The preset with its `screen`: POST that object (not the whole preset) to /api/screen."""
    found = _presets().get(preset_id)
    if found is None:
        raise ApiError(404, ErrorCode.UNKNOWN_PRESET, f"No preset {preset_id!r}")
    return PresetResponse(build_id=builds.build_id(), preset=found)
