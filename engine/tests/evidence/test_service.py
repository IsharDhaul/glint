"""`build_report` on real fixtures: items by id, availability, risk diff, guidance labels replayed
from `glint llm record glint.evidence.suite:run`, fetching only through `core/http.py`."""

import ast
import asyncio
import gzip
from datetime import date
from pathlib import Path

import httpx
import pytest

from glint.core.errors import GlintError
from glint.core.http import SecGateway
from glint.core.paths import Paths
from glint.core.settings import REPO_ROOT, Settings
from glint.evidence.availability import Calendar
from glint.evidence.models import EvidenceKind, EvidenceReport, GuidanceLabel
from glint.evidence.service import build_report, document_text
from glint.fixtures.sec_text import FIXTURE_DIR
from glint.llm.client import Gateway
from tests.evidence.conftest import replay_gateway, unpack_text_fixtures, write_bulk

PACKAGE = REPO_ROOT / "engine" / "glint" / "evidence"
NETWORK_MODULES = {"httpx", "requests", "urllib", "urllib3", "socket", "aiohttp", "http"}


def _no_gateway() -> SecGateway:
    raise AssertionError("opened the SEC gateway although every document was cached")


def report(
    ticker: str, paths: Paths, calendar: Calendar, labeller: Gateway | None = None
) -> EvidenceReport:
    return asyncio.run(
        build_report(
            ticker,
            date(2026, 6, 1),
            paths=paths,
            calendar=calendar,
            sec=_no_gateway,
            labeller=labeller,
        )
    )


def test_no_network_outside_the_sec_gateway() -> None:
    """No evidence module opens a connection; only fetch/service/cli/eval reach SEC, and only
    through core/http.py."""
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
            assert path.name in {"fetch.py", "service.py", "cli.py", "eval_cli.py"}, path.name


def test_adbe_items_ids_and_availability(evidence_paths: Paths, calendar: Calendar) -> None:
    r = report("ADBE", evidence_paths, calendar)
    assert (r.ticker, r.cik, r.company_name, r.complete) == (
        "ADBE",
        "0000796343",
        "ADOBE INC.",
        True,
    )
    filings = [(i.id, i.available_from) for i in r.items if i.kind is EvidenceKind.FILING]
    assert filings == [
        ("filing:0000796343-26-000109", date(2026, 6, 12)),  # 16:08 New York on 06-11
        ("filing:0000796343-26-000112", date(2026, 6, 15)),  # 06:04 on 06-15
        ("filing:0000796343-26-000144", date(2026, 9, 9)),  # 16:38 on 09-08
        ("filing:0000796343-26-000147", date(2026, 9, 11)),  # 16:06 on 09-10
        ("filing:0000796343-26-000156", date(2026, 9, 23)),  # 16:04 on 09-22
    ]
    pr = next(
        i
        for i in r.items
        if i.kind is EvidenceKind.PRESS_RELEASE and i.accession == "0000796343-26-000147"
    )
    assert pr.id == "press_release:0000796343-26-000147:adbeex991q326.htm:200-231"
    assert pr.text == "Adobe Reports Record Q3 Results"
    assert pr.url == (
        "https://www.sec.gov/Archives/edgar/data/796343/000079634326000147/adbeex991q326.htm"
    )
    labels = {lr.accession: lr for lr in r.labels}
    assert all(lr.status == "not_run" for lr in labels.values()) and len(labels) == 3


def test_every_item_quotes_its_document_verbatim(
    evidence_paths: Paths, calendar: Calendar, tmp_path: Path
) -> None:
    """For every item with offsets, the cached document's text at [start, end) is the item's
    text: the id is enough to find and re-read the evidence."""
    for ticker in ("ADBE", "AAPL"):
        r = report(ticker, evidence_paths, calendar, replay_gateway(tmp_path))
        for i in r.items:
            if i.document is None or i.start == i.end:
                continue
            acc = i.source_accession or i.accession
            folder = next((evidence_paths.raw_dir / "sec-text").glob(f"*/{acc}"))
            assert document_text(folder, i.document)[i.start : i.end] == i.text, i.id
            assert i.id == f"{i.kind.value}:{acc}:{i.document}:{i.start}-{i.end}"


def test_aapl_risk_headings_against_the_previous_10k(
    evidence_paths: Paths, calendar: Calendar
) -> None:
    r = report("AAPL", evidence_paths, calendar)
    added = [i for i in r.items if i.kind is EvidenceKind.RISK_HEADING_ADDED]
    removed = [i for i in r.items if i.kind is EvidenceKind.RISK_HEADING_REMOVED]
    assert (len(added), len(removed)) == (11, 10)
    assert all(
        i.accession == "0000320193-26-000026" and i.available_from == date(2026, 11, 3)
        for i in added + removed
    )
    assert all(i.compared_to == "0000320193-25-000079" for i in added + removed)
    gone = removed[0]
    assert gone.source_accession == "0000320193-25-000079"
    assert gone.id.startswith("risk_heading_removed:0000320193-25-000079:aapl-20250927.htm:")
    assert gone.url.endswith("/000032019325000079/aapl-20250927.htm")
    notes = {(n.accession, n.code) for n in r.notes}
    assert ("0001140361-26-042798", "no_press_release") in notes


def test_guidance_labels_replayed_are_choices_and_quote_the_release(
    evidence_paths: Paths, calendar: Calendar, tmp_path: Path
) -> None:
    r = report("ADBE", evidence_paths, calendar, replay_gateway(tmp_path))
    q3 = [
        i
        for i in r.items
        if i.kind is EvidenceKind.GUIDANCE and i.accession == "0000796343-26-000147"
    ]
    assert q3, "no guidance found in ADBE's Q3 release"
    for i in q3:
        assert i.label is not None and i.label.choice is True
        assert i.label.model == "claude-haiku-5-5"
        assert i.label.prompt_version.startswith("1")
        assert i.available_from == date(2026, 9, 11)
    by_text = {i.text: i for i in q3}
    fy = by_text["Total revenue\t$26.576 billion to $26.626 billion"]
    assert fy.label is not None and fy.label.value is GuidanceLabel.RAISED
    assert fy.context is not None and fy.context.text.endswith("updated FY2026 targets:")
    ok = [lr for lr in r.labels if lr.status == "labelled"]
    assert len(ok) == 3 and all(lr.units > 0 and lr.dropped == [] for lr in ok)


def _sec_server(fixture: str, requests: list[httpx.Request]) -> httpx.MockTransport:
    files = {
        gz.name.removesuffix(".gz"): gzip.decompress(gz.read_bytes())
        for gz in (FIXTURE_DIR / fixture).glob("*.gz")
    }

    def handle(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        name = request.url.path.rsplit("/", 1)[-1]
        if name.endswith("-index.htm"):
            name = "index.htm"
        if name in files:
            return httpx.Response(200, content=files[name])
        return httpx.Response(404)

    return httpx.MockTransport(handle)


def test_missing_8k_is_fetched_through_the_gateway_once(
    settings: Settings, calendar: Calendar
) -> None:
    """ADBE's Q3 8-K is not cached: it is fetched (8-K, index, EX-99.1) through SecGateway,
    then read from the cache on the next run."""
    write_bulk(settings.raw_dir)
    unpack_text_fixtures(settings.raw_dir, ("ADBE-8-K-2026-06", "ADBE-8-K-7.01"))
    paths = Paths.from_settings(settings)
    log: list[httpx.Request] = []

    def gateway() -> SecGateway:
        return SecGateway(settings, transport=_sec_server("ADBE-8-K-2026-09", log))

    r = asyncio.run(
        build_report("ADBE", date(2026, 9, 10), paths=paths, calendar=calendar, sec=gateway)
    )
    assert {req.url.host for req in log} == {"www.sec.gov"}
    assert sorted(str(req.url).rsplit("/", 1)[-1] for req in log) == [
        "0000796343-26-000147-index.htm",
        "adbe-20260910.htm",
        "adbeex991q326.htm",
    ]
    assert any(i.kind is EvidenceKind.PRESS_RELEASE for i in r.items)
    again = asyncio.run(
        build_report("ADBE", date(2026, 9, 10), paths=paths, calendar=calendar, sec=_no_gateway)
    )
    assert [i.id for i in again.items] == [i.id for i in r.items]


def test_unknown_ticker_and_no_bulk_are_errors(settings: Settings, calendar: Calendar) -> None:
    paths = Paths.from_settings(settings)
    with pytest.raises(GlintError, match="no SEC bulk download"):
        report("ADBE", paths, calendar)
    write_bulk(settings.raw_dir)
    with pytest.raises(GlintError, match="ZZZZ"):
        report("ZZZZ", paths, calendar)
