"""Stage registry: order, dependencies, and the WT-06 stubs failing clearly."""

from pathlib import Path

import pytest

from glint.contracts.pipeline import BuildContext, Stage
from glint.core.paths import Paths
from glint.core.settings import Settings
from glint.pipeline.stages import (
    STAGE_ORDER,
    StageFailedError,
    default_stages,
    validate_order,
)


def test_order_matches_the_brief() -> None:
    assert STAGE_ORDER == (
        "download_sec", "extract_facts", "companies", "financials", "prices", "price_stats",
        "metrics", "flags_quality", "archive_snapshot", "publish",
    )  # fmt: skip


def test_every_stage_satisfies_the_contract_and_deps_run_first() -> None:
    stages = default_stages()
    assert all(isinstance(s, Stage) for s in stages)
    validate_order(stages)


def test_metrics_stub_fails_clearly(settings: Settings, tmp_path: Path) -> None:
    metrics = next(s for s in default_stages() if s.name == "metrics")
    ctx = BuildContext("20261030T000000Z", settings, Paths.from_settings(settings), tmp_path / "b")
    with pytest.raises(StageFailedError, match="WT-06"):
        metrics.run(ctx)
