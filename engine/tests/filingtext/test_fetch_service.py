"""Fetching through the SEC gateway, the cache, the CLI, and no network outside core/http.py."""

import ast
import asyncio
import gzip
import shutil
import zipfile
from pathlib import Path

import httpx
import orjson
import pytest
from typer.testing import CliRunner

from glint.cli import app
from glint.core.http import SecGateway
from glint.core.paths import Paths
from glint.core.settings import REPO_ROOT, Settings
from glint.filingtext import cli as text_cli
from glint.filingtext import pipeline, service
from glint.filingtext.config import load_config
from glint.filingtext.fetch import FetchedFiling, fetch_filing
from glint.filingtext.locate import latest_filing, parse_filing_index
from glint.filingtext.models import FilingText
from glint.fixtures.sec import FIXTURE_DIR as SEC_FIXTURES
from glint.fixtures.sec_text import FIXTURE_DIR, materialize, trim_html

PACKAGE = REPO_ROOT / "engine" / "glint" / "filingtext"
NETWORK_MODULES = {"httpx", "requests", "urllib", "urllib3", "socket", "aiohttp", "http"}


def test_no_network_outside_the_sec_gateway() -> None:
    """No filing-text module opens a connection itself; only fetch.py, service.py and cli.py
    reach SEC, and only through core/http.py."""
    for path in sorted(PACKAGE.glob("*.py")):
        tree = ast.parse(path.read_text())
        names: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names |= {a.name for a in node.names}
            elif isinstance(node, ast.ImportFrom) and node.module:
                names.add(node.module)
        assert not {n.split(".")[0] for n in names} & NETWORK_MODULES, path.name
        if "glint.core.http" in names:
            assert path.name in {"fetch.py", "service.py", "cli.py"}, path.name


def _ntr_server(requests: list[httpx.Request]) -> httpx.MockTransport:
    fixture = FIXTURE_DIR / "NTR-40-F"
    files = {gz.name.removesuffix(".gz"): gzip.decompress(gz.read_bytes())
             for gz in fixture.glob("*.gz")}  # fmt: skip

    def handle(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        name = request.url.path.rsplit("/", 1)[-1]
        if name.endswith("-index.htm"):
            name = "index.htm"
        if name in files:
            return httpx.Response(200, content=files[name])
        return httpx.Response(404)

    return httpx.MockTransport(handle)


def _ntr_filing():
    manifest = orjson.loads((FIXTURE_DIR / "NTR-40-F" / "filing.json").read_bytes())
    return FetchedFiling.from_folder(FIXTURE_DIR / "NTR-40-F").filing, manifest


def test_fetch_40f_through_the_gateway_then_from_cache(settings: Settings) -> None:
    filing, manifest = _ntr_filing()
    requests: list[httpx.Request] = []

    async def fetch(log: list[httpx.Request]) -> FetchedFiling:
        async with SecGateway(settings, transport=_ntr_server(log)) as gw:
            return await fetch_filing(gw, settings.raw_dir, filing)

    fetched = asyncio.run(fetch(requests))
    base = "https://www.sec.gov/Archives/edgar/data/1725964/000119312526081326"
    urls = [str(r.url) for r in requests]
    assert urls[0] == f"{base}/d56746d40f.htm"
    assert urls[1] == f"{base}/0001193125-26-081326-index.htm"
    assert len(urls) == 2 + 10  # primary, index, EX-99.1 to EX-99.10
    assert all(r.headers["User-Agent"] == settings.sec_user_agent for r in requests)
    assert [d.type for d in fetched.documents] == [d["type"] for d in manifest["documents"]]
    assert fetched.folder == settings.raw_dir / "sec-text" / "0001725964" / "0001193125-26-081326"
    # The trimmed fixture served here is a trimmed copy: the cache holds what was served.
    assert (fetched.folder / "d56746dex991.htm").exists()
    assert not list(fetched.folder.glob("*.meta.json"))

    again: list[httpx.Request] = []
    cached = asyncio.run(fetch(again))
    assert again == [] and cached.documents == fetched.documents


def test_filing_index_parsing() -> None:
    raw = gzip.decompress((FIXTURE_DIR / "NTR-40-F" / "index.htm.gz").read_bytes())
    entries = parse_filing_index(raw)
    assert entries[0].document == "d56746d40f.htm" and entries[0].type == "40-F"
    pdfs = [e for e in entries if e.document.endswith(".pdf")]
    assert pdfs, "the index lists courtesy PDFs, which are never fetched"


def _submissions(folder: Path) -> dict[str, object]:
    """AAPL's submissions index as SEC shapes it, with a newer 10-K/A that must be skipped."""
    f = orjson.loads((folder / "filing.json").read_bytes())["filing"]
    q = orjson.loads((FIXTURE_DIR / "AAPL-10-Q" / "filing.json").read_bytes())["filing"]
    rows = [
        ("0000320193-26-000099", "2026-11-20", "10-K/A", "2026-09-26", "aapl-10ka.htm"),
        (f["accession"], f["filed"], f["form"], f["report_date"], f["primary_document"]),
        (q["accession"], q["filed"], q["form"], q["report_date"], q["primary_document"]),
    ]
    cols = ("accessionNumber", "filingDate", "form", "reportDate", "primaryDocument")
    return {
        "cik": "320193",
        "name": "Apple Inc.",
        "filings": {"recent": {c: [r[i] for r in rows] for i, c in enumerate(cols)}},
    }


def _bulk(raw: Path) -> None:
    folder = raw / "sec" / "2026-12-04"
    folder.mkdir(parents=True)
    shutil.copy(SEC_FIXTURES / "company_tickers_exchange.json", folder)
    with zipfile.ZipFile(folder / "submissions.zip", "w") as zf:
        zf.writestr("CIK0000320193.json", orjson.dumps(_submissions(FIXTURE_DIR / "AAPL-10-K")))
    (folder / "manifest.json").write_text("{}")


def test_latest_annual_skips_amendments() -> None:
    sub = _submissions(FIXTURE_DIR / "AAPL-10-K")
    f = latest_filing(sub, ("10-K", "20-F", "40-F"))
    assert f is not None and f.accession == "0000320193-26-000026"


def _no_gateway() -> SecGateway:
    raise AssertionError("built a gateway although every document was cached")


def test_ticker_to_extraction_uses_the_cache(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    _bulk(settings.raw_dir)
    for name in ("AAPL-10-K", "AAPL-10-Q"):
        materialize(FIXTURE_DIR / name, settings.raw_dir)
    paths = Paths.from_settings(settings)

    async def read(quarterly: bool = False) -> tuple[service.Company, FilingText, Path]:
        return await service.read_filing_text(
            "aapl", paths=paths, gateway=_no_gateway, quarterly=quarterly
        )

    company, ft, folder = asyncio.run(read())
    assert (company.cik, company.ticker) == ("0000320193", "AAPL")
    assert ft.accession == "0000320193-26-000026"
    cache = service.cache_path(folder, load_config())
    assert cache.exists() and ft.extractor_version in cache.name

    def boom(*_a: object, **_k: object) -> None:
        raise AssertionError("re-extracted despite a cached extraction")

    q = asyncio.run(read(quarterly=True))[1]  # not cached yet: extracted here
    assert q.form == "10-Q"
    monkeypatch.setattr(service, "extract_filing", boom)
    assert asyncio.run(read())[1] == ft


def test_a_config_change_changes_the_cache_key(tmp_path: Path) -> None:
    src = (REPO_ROOT / "config" / "filingtext.yaml").read_text()
    other = tmp_path / "filingtext.yaml"
    other.write_text(src.replace("min_words: 12", "min_words: 13"))
    a, b = load_config(), load_config(other)
    assert pipeline.extractor_version(a) != pipeline.extractor_version(b)
    assert service.cache_path(tmp_path, a) != service.cache_path(tmp_path, b)


def test_unknown_ticker_says_what_to_do(settings: Settings) -> None:
    paths = Paths.from_settings(settings)
    with pytest.raises(service.FilingTextError, match="glint ingest sec"):
        service.resolve_company("AAPL", paths)
    _bulk(settings.raw_dir)
    with pytest.raises(service.FilingTextError, match="not in SEC's ticker list"):
        service.resolve_company("ZZZZQ", paths)


def test_cli_prints_excerpts_with_offsets(db_dir: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    raw = db_dir.parent / "raw"
    _bulk(raw)
    materialize(FIXTURE_DIR / "AAPL-10-K", raw)
    monkeypatch.setenv("GLINT_SEC_USER_AGENT", "Glint tests glint-tests@example.org")
    # configure_logging would bind the glint logger to CliRunner's (soon closed) stderr.
    monkeypatch.setattr(text_cli, "configure_logging", lambda: None)
    result = CliRunner().invoke(app, ["text", "AAPL"], terminal_width=200)
    assert result.exit_code == 0, result.output
    out = result.output
    assert "AAPL Apple Inc. · 10-K filed 2026-11-03" in out
    assert "aapl-20260926.htm · 1 · 8524–8679" in out  # the one-liner's offsets
    assert "Macroeconomic and Industry Risks" in out
    as_json = CliRunner().invoke(app, ["text", "AAPL", "--json"])
    assert as_json.exit_code == 0, as_json.output
    assert orjson.loads(as_json.stdout)["accession"] == "0000320193-26-000026"


def test_trimming_keeps_text_and_blocks() -> None:
    html = (
        b"<html><head><script>x()</script></head><body>"
        b"<ix:header><ix:hidden>secret</ix:hidden></ix:header>"
        b'<p id="a" class="c" style="color:red;font-weight:700">Hello '
        b'<ix:nonFraction name="n" contextRef="c">12</ix:nonFraction><img src="x.jpg"></p>'
        b"<!-- comment --></body></html>"
    )
    trimmed = trim_html(html)
    assert b"secret" not in trimmed and b"ix:" not in trimmed and b"img" not in trimmed
    assert b"color" not in trimmed and b"font-weight:700" in trimmed


def test_cache_is_redone_when_corrupt_or_for_another_name(tmp_path: Path) -> None:
    folder = materialize(FIXTURE_DIR / "AAPL-10-K", tmp_path / "raw")
    fetched = FetchedFiling.from_folder(folder)
    cfg = load_config()
    first = service.extract_folder(fetched, cfg, "Apple Inc.")
    path = service.cache_path(folder, cfg)
    path.write_text(path.read_text()[:100])  # a truncated file, as a killed run could leave
    assert service.extract_folder(fetched, cfg, "Apple Inc.") == first
    other = service.extract_folder(fetched, cfg, None)
    assert other.company_name is None
    assert service.extract_folder(fetched, cfg, "Apple Inc.").company_name == "Apple Inc."


def test_a_missing_exhibit_doesnt_block_the_filing_and_is_retried(settings: Settings) -> None:
    filing, _ = _ntr_filing()
    requests: list[httpx.Request] = []
    server = _ntr_server(requests)

    def flaky(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("d56746dex994.htm"):
            requests.append(request)
            return httpx.Response(404)
        return server.handle_request(request)

    async def fetch(transport: httpx.MockTransport) -> FetchedFiling:
        async with SecGateway(settings, transport=transport) as gw:
            return await fetch_filing(gw, settings.raw_dir, filing)

    fetched = asyncio.run(fetch(httpx.MockTransport(flaky)))
    missing = [d for d in fetched.documents if d.missing]
    assert [d.name for d in missing] == ["d56746dex994.htm"] and "404" in (missing[0].missing or "")
    ft = service.extract_folder(fetched, load_config(), "Nutrien Ltd.")
    info = next(d for d in ft.documents if d.name == "d56746dex994.htm")
    assert not info.read and info.reason.startswith("not fetched")
    assert ft.one_liner is not None  # the AIF was still read

    retry: list[httpx.Request] = []
    again = asyncio.run(fetch(_ntr_server(retry)))
    assert [r.url.path.rsplit("/", 1)[-1] for r in retry] == ["d56746dex994.htm"]
    assert again.complete
    redone = service.extract_folder(again, load_config(), "Nutrien Ltd.")
    assert next(d for d in redone.documents if d.name == "d56746dex994.htm").reason == (
        "opening text names 'consent'"
    )
