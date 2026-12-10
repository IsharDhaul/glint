# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false
"""`GET /api/filings/{ticker}/text` on a real filing, end to end: what it returns is pinned byte
for byte, and a warm request stays inside its budget (config/perf.yaml).

The raw folder is what `glint ingest sec` and `glint text AAPL` leave behind: a bulk folder whose
`submissions.zip` holds AAPL's index among many other members (zip64, like SEC's), and AAPL's
trimmed 10-K fixture with its extraction cached after the first request.

`filing_text_aapl.json` is the route's body, recorded before the submissions lookup changed
(fix/filing-text-latency), with the build id and the extractor version replaced by placeholders:
the version carries a hash of the extractor's source, so it moves with every edit there. A
deliberate change to what the extractor produces rewrites the file:
`uv run python -m tests.api.test_filing_text_route` (from engine/), reviewed like any diff.
"""

import shutil
import tempfile
import time
import zipfile
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import orjson
import pytest
import yaml
from fastapi.testclient import TestClient

from glint.api.app import create_app
from glint.api.build import Build, BuildManager
from glint.api.routers import filings
from glint.core.paths import Paths
from glint.core.settings import REPO_ROOT
from glint.filingtext import service
from glint.filingtext.config import load_config
from glint.fixtures.sec import FIXTURE_DIR as SEC_FIXTURES
from glint.fixtures.sec_text import FIXTURE_DIR, materialize
from glint.user.db import UserDatabase

PIN = Path(__file__).parent / "filing_text_aapl.json"
PERF = yaml.safe_load((REPO_ROOT / "config" / "perf.yaml").read_text())["filing_text"]
PIN_MEMBERS = 70_000  # past zip's 65,535-entry limit, so the archive carries a zip64 end record


def submissions_index() -> dict[str, Any]:
    """AAPL's submissions index as SEC shapes it, with a newer 10-K/A that must be skipped."""
    f = orjson.loads((FIXTURE_DIR / "AAPL-10-K" / "filing.json").read_bytes())["filing"]
    rows = [
        ("0000320193-26-000099", "2026-11-20", "10-K/A", "2026-09-26", "aapl-10ka.htm"),
        (f["accession"], f["filed"], f["form"], f["report_date"], f["primary_document"]),
    ]
    cols = ("accessionNumber", "filingDate", "form", "reportDate", "primaryDocument")
    return {
        "cik": "320193",
        "name": "Apple Inc.",
        "filings": {"recent": {c: [r[i] for r in rows] for i, c in enumerate(cols)}},
    }


def write_raw(raw: Path, members: int) -> Paths:
    """A bulk folder and AAPL's cached 10-K; AAPL's index sits among `members` others."""
    folder = raw / "sec" / "2026-12-04"
    folder.mkdir(parents=True)
    shutil.copy(SEC_FIXTURES / "company_tickers_exchange.json", folder)
    with zipfile.ZipFile(folder / "submissions.zip", "w", zipfile.ZIP_DEFLATED) as zf:
        half = members // 2
        for i in range(half):  # other companies' indexes, before and after AAPL's
            zf.writestr(f"CIK{9_000_000_000 + i:010d}.json", b"{}", zipfile.ZIP_STORED)
        zf.writestr("CIK0000320193.json", orjson.dumps(submissions_index()))
        zf.writestr("CIK0000320193-submissions-001.json", b'{"filingDate": []}')
        for i in range(half, members):
            zf.writestr(f"CIK{9_000_000_000 + i:010d}.json", b"{}", zipfile.ZIP_STORED)
    (folder / "manifest.json").write_text("{}")
    materialize(FIXTURE_DIR / "AAPL-10-K", raw)
    return Paths(raw_dir=raw, db_dir=raw.parent / "data")


def route_client(
    data_dir: Path, paths: Paths, user_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> TestClient:
    """A client whose build answers like a real one for AAPL, reading `paths`."""
    monkeypatch.setattr(Build, "synthetic", property(lambda self: False))

    def symbol(build: Build, ticker: str) -> str:
        return ticker.strip().upper()

    monkeypatch.setattr(filings, "_symbol", symbol)
    monkeypatch.setattr(filings, "paths", lambda: paths)
    manager = BuildManager(Paths(raw_dir=paths.raw_dir, db_dir=data_dir))
    return TestClient(create_app(manager, user_db=UserDatabase(user_dir / "user.sqlite")))


def pinned_form(body: bytes) -> bytes:
    """The body with the two values that legitimately move replaced by placeholders."""
    doc = orjson.loads(body)
    out = body.replace(f'"build_id":"{doc["build_id"]}"'.encode(), b'"build_id":"<build>"', 1)
    version = doc["filing"]["extractor_version"]
    return out.replace(f'"extractor_version":"{version}"'.encode(), b'"extractor_version":"<v>"')


@pytest.fixture
def aapl_client(
    small_data_dir: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[TestClient]:
    paths = write_raw(tmp_path / "raw", PIN_MEMBERS)
    with zipfile.ZipFile(paths.sec_raw / "2026-12-04" / "submissions.zip") as zf:
        assert len(zf.infolist()) > 0xFFFF  # the zip64 end record is exercised
    yield route_client(small_data_dir, paths, tmp_path, monkeypatch)


@pytest.mark.slow
def test_route_body_is_pinned_byte_for_byte(aapl_client: TestClient) -> None:
    first = aapl_client.get("/api/filings/aapl/text")  # extracts, then caches
    assert first.status_code == 200, first.text
    warm = aapl_client.get("/api/filings/AAPL/text")  # served from the cache
    assert warm.content == first.content
    ft = orjson.loads(warm.content)["filing"]
    assert ft["accession"] == "0000320193-26-000026" and ft["form"] == "10-K"
    assert ft["extractor_version"] == service.cache_path(Path(), load_config()).stem[8:]
    assert pinned_form(warm.content) == PIN.read_bytes(), (
        "the route's body changed: if the extractor changed on purpose, rewrite the pin with"
        " `uv run python -m tests.api.test_filing_text_route` and review the diff"
    )


def _p50_p95(call: Callable[[], None], runs: int) -> tuple[float, float]:
    call()  # warm-up: the build, the search index and the cached extraction
    timings: list[float] = []
    for _ in range(runs):
        start = time.perf_counter()
        call()
        timings.append((time.perf_counter() - start) * 1000)
    timings.sort()
    return timings[runs // 2], timings[int(runs * 0.95) - 1]


@pytest.mark.slow
@pytest.mark.perf
def test_filing_text_p95(
    small_data_dir: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    record_property: Callable[[str, object], None],
) -> None:
    """A warm request with SEC's shape of zip: the budget and the zip's size are config's."""
    paths = write_raw(tmp_path / "raw", int(PERF["zip_members"]))
    client = route_client(small_data_dir, paths, tmp_path, monkeypatch)

    def call() -> None:
        r = client.get("/api/filings/AAPL/text")
        assert r.status_code == 200 and r.json()["filing"] is not None

    p50, p95 = _p50_p95(call, int(PERF["runs"]))
    record_property("filing_text_p50_ms", round(p50, 1))
    record_property("filing_text_p95_ms", round(p95, 1))
    budget = float(PERF["p95_ms"])
    assert p95 < budget, f"/api/filings/AAPL/text p50 {p50:.1f} ms, p95 {p95:.1f} ms"


def _rewrite_pin() -> None:
    """Record the pin from the route as it is now (see the module docstring)."""
    from glint.contracts.metrics import load_registry  # noqa: PLC0415
    from tests.api.conftest import write_test_build  # noqa: PLC0415

    with tempfile.TemporaryDirectory() as tmp, pytest.MonkeyPatch.context() as mp:
        base = Path(tmp)
        data = base / "data"
        write_test_build(data, "syn-small", load_registry(treat_all_as_live=True))
        client = route_client(data, write_raw(base / "raw", 10), base, mp)
        r = client.get("/api/filings/AAPL/text")
        assert r.status_code == 200, r.text
        PIN.write_bytes(pinned_form(r.content))


if __name__ == "__main__":
    _rewrite_pin()
