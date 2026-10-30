"""The real stages end to end, against a fake SEC and a fake price provider.

metrics and flags_quality are stand-ins (WT-06 hasn't merged): they write an empty-valued
metrics_snapshot and no flags, so archive_snapshot and publish run for real.
"""

from datetime import date
from pathlib import Path

import duckdb
import httpx
import pytest

from glint.contracts.db import metrics_snapshot_ddl
from glint.contracts.metrics import load_registry
from glint.contracts.pipeline import BuildContext, BuildOptions
from glint.core.http import SecGateway
from glint.core.paths import Paths
from glint.core.settings import Settings
from glint.ingest.prices.models import Bar
from glint.ingest.prices.provider import PriceProvider
from glint.ingest.prices.store import PriceStore
from glint.pipeline.runner import Runner
from glint.pipeline.stages import BaseStage, connect_build, default_stages
from glint.pipeline.swap import read_pointer
from tests.ingest_sec.test_run import bodies
from tests.pipeline.helpers import FakeStage, ticking_clock
from tests.prices.helpers import FakeProvider


def fake_sec() -> tuple[httpx.MockTransport, list[str]]:
    files = bodies()
    seen: list[str] = []

    def handler(req: httpx.Request) -> httpx.Response:
        name = req.url.path.rsplit("/", 1)[-1]
        if req.headers.get("If-None-Match") == f'"{name}"':
            seen.append(f"304 {name}")
            return httpx.Response(304)
        seen.append(f"200 {name}")
        return httpx.Response(200, content=files[name], headers={"ETag": f'"{name}"'})

    return httpx.MockTransport(handler), seen


def write_snapshot(ctx: BuildContext) -> None:
    registry = load_registry()
    with connect_build(ctx) as con:
        con.execute("DROP TABLE IF EXISTS metrics_snapshot")
        con.execute(metrics_snapshot_ddl(registry))
        con.execute(
            "INSERT INTO metrics_snapshot (cik, ticker, name, sector, kind, exchange, "
            "is_foreign_filer, is_stale, has_facts) SELECT cik, coalesce(primary_ticker, cik), "
            "name, sector, kind, exchange, is_foreign_filer, false, has_facts FROM companies"
        )


def stages(transport: httpx.MockTransport, provider: PriceProvider) -> list[BaseStage]:
    out: list[BaseStage] = []
    for s in default_stages(
        gateway=lambda settings: SecGateway(settings, transport=transport),
        provider=lambda _settings, _tickers: provider,
    ):
        if s.name == "metrics":
            out.append(FakeStage("metrics", s.deps, action=write_snapshot))
        elif s.name == "flags_quality":
            out.append(FakeStage("flags_quality", s.deps))
        else:
            out.append(s)
    return out


@pytest.fixture
def user_db_spy(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> list[Path]:
    opened: list[Path] = []
    real = duckdb.connect

    def spy(database: str = ":memory:", *args: object, **kwargs: object) -> object:
        opened.append(Path(database).resolve())
        return real(database, *args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(duckdb, "connect", spy)
    return opened


def test_cold_then_warm_then_offline(settings: Settings, user_db_spy: list[Path]) -> None:
    paths = Paths.from_settings(settings)
    transport, seen = fake_sec()
    provider = FakeProvider()
    runner = Runner(settings, stages(transport, provider), clock=ticking_clock())

    cold = runner.run()
    assert cold.status in {"ok", "warn"}, cold.error
    assert cold.published
    st = {s.name: s.status for s in cold.stages}
    assert st["download_sec"] == "ok" and st["extract_facts"] == "ok"
    assert all(x.startswith("200") for x in seen)

    with duckdb.connect(str(cold.build_db), read_only=True) as con:
        companies = con.execute("SELECT count(*) FROM companies").fetchone()
        financials = con.execute("SELECT count(DISTINCT cik) FROM financials").fetchone()
        stats = con.execute("SELECT ticker FROM price_stats ORDER BY ticker").fetchall()
        meta = dict(con.execute("SELECT key, value FROM build_meta").fetchall())
    assert companies == (5,) and financials is not None and financials[0] >= 3
    assert stats == [("AAPL",), ("MSFT",)]
    assert meta["build_id"] == cold.build_id and meta["synthetic"] == "false"
    assert meta["as_of_prices"] == provider.calls[-1].isoformat()
    archive = paths.snapshots / "date=2026-10-30"
    assert sorted(p.name for p in archive.iterdir()) == [
        "build.json", "flags.parquet", "metric_notes.parquet", "metrics_snapshot.parquet",
    ]  # fmt: skip

    # Same day again: SEC answers 304, facts_raw and companies.parquet are reused.
    seen.clear()
    warm = runner.run()
    assert warm.published, warm.error
    st = {s.name: s for s in warm.stages}
    assert st["download_sec"].status == "skipped"
    assert st["extract_facts"].status == "skipped"
    assert "reused" in (st["companies"].note or "")
    assert st["financials"].status == "ok", "financials always recompute"
    assert all(x.startswith("304") for x in seen)
    assert st["prices"].status == "skipped", "no new dates to fetch"

    # Offline rebuild: no network at all.
    seen.clear()
    offline = runner.run(BuildOptions(no_download=True))
    assert offline.published, offline.error
    assert seen == []
    st = {s.name: s for s in offline.stages}
    assert st["download_sec"].skip_reason and st["prices"].skip_reason

    pointer = read_pointer(paths)
    assert pointer is not None and pointer.build_id == offline.build_id
    assert sorted(p.stem for p in paths.builds_dir.glob("*.duckdb")) == [
        warm.build_id, offline.build_id,
    ]  # fmt: skip
    assert paths.user_db.resolve() not in user_db_spy


def test_price_stats_follow_ticker_changes(settings: Settings) -> None:
    """config/ticker_changes.yaml: TCBI trades as TXCP from 2026-11-09 (same CIK)."""
    paths = Paths.from_settings(settings)
    store = PriceStore(paths)
    days = [date(2026, 11, d) for d in (4, 5, 6, 9, 10)]

    def bar(t: str, d: date) -> Bar:
        return Bar(t, d, 50.0, 50.0, 50.0, 50.0 + d.day, 1000.0, 50.0)

    with store.writer():
        for d in days:
            store.write_day(d, [bar("TCBI" if d < date(2026, 11, 9) else "TXCP", d)], source="t")
    ctx = BuildContext("20261111T091500Z", settings, paths, paths.build_db("20261111T091500Z"))
    ctx.build_db.parent.mkdir(parents=True)
    with connect_build(ctx) as con:
        from glint.pipeline.stages import init_build_tables  # noqa: PLC0415

        init_build_tables(con)
    price_stats = next(s for s in default_stages() if s.name == "price_stats")
    price_stats.run(ctx)
    with duckdb.connect(str(ctx.build_db), read_only=True) as con:
        rows = con.execute("SELECT ticker, history_days, close FROM price_stats").fetchall()
    assert rows == [("TXCP", 5, 60.0)]
