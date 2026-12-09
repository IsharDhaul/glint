"""Cases from the WT-65 review: a named release that wasn't fetched, the earlier 10-K on an older
index page, a filing that can't be fetched, a label run with no answer, a release without a
headline."""

import asyncio
import copy
import zipfile
from dataclasses import replace
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import httpx
import orjson

from glint.core.http import SecGateway
from glint.core.paths import Paths
from glint.core.settings import Settings
from glint.evidence.availability import Calendar
from glint.evidence.config import load_config
from glint.evidence.fetch import press_release
from glint.evidence.filings import FilingEvent
from glint.evidence.models import EvidenceKind, EvidenceReport
from glint.evidence.service import Collected, When, current_report_items, resolve_company
from glint.filingtext.fetch import FetchedDocument, FetchedFiling
from glint.filingtext.locate import FilingRef
from tests.evidence.conftest import (
    BULK_DAY,
    replay_gateway,
    submission,
    unpack_text_fixtures,
    write_bulk,
)

CFG = load_config()
AAPL = "0000320193"


def _no_gateway() -> SecGateway:
    raise AssertionError("opened the SEC gateway although every document was cached")


def _report(
    ticker: str, since: date, paths: Paths, calendar: Calendar, **kw: Any
) -> EvidenceReport:
    from glint.evidence.service import build_report  # noqa: PLC0415 (keeps the import list short)

    kw.setdefault("sec", _no_gateway)
    return asyncio.run(build_report(ticker, since, paths=paths, calendar=calendar, **kw))


def test_a_named_release_that_was_not_fetched_is_never_swapped_for_another(
    tmp_path: Path,
) -> None:
    """NVDA's list names 99.1 the press release; with 99.1 unfetched, 99.3's opening text also
    says "press release", and must not stand in for it."""
    folder = unpack_text_fixtures(tmp_path, ("NVDA-8-K",))["NVDA-8-K"]
    fetched = FetchedFiling.from_folder(folder)
    docs = [
        replace(d, missing="HTTP 503") if d.name == "q3fy27pr.htm" else d for d in fetched.documents
    ]
    (folder / "q3fy27pr.htm").unlink()
    pr = press_release(replace(fetched, documents=docs), CFG)
    assert pr.doc is None and pr.choice.document is None
    assert "EX-99.1 q3fy27pr.htm is named" in pr.choice.reason
    assert "not fetched (HTTP 503)" in pr.choice.reason


def _aapl_with_older_page(raw: Path, *, page_in_zip: bool) -> None:
    """AAPL's index with the FY2025 10-K moved from `recent` to an older page."""
    write_bulk(raw)
    sub = copy.deepcopy(submission(AAPL))
    rec = sub["filings"]["recent"]
    i = rec["accessionNumber"].index("0000320193-25-000079")
    page = {k: [v[i]] for k, v in rec.items()}
    for v in rec.values():
        del v[i]
    name = "CIK0000320193-submissions-002.json"
    sub["filings"]["files"] = [{"name": name, "filingCount": 1}]
    zpath = raw / "sec" / BULK_DAY / "submissions.zip"
    with zipfile.ZipFile(zpath) as zf:
        entries = {n: zf.read(n) for n in zf.namelist()}
    entries["CIK0000320193.json"] = orjson.dumps(sub)
    if page_in_zip:
        entries[name] = orjson.dumps(page)
    with zipfile.ZipFile(zpath, "w") as zf:
        for n, b in entries.items():
            zf.writestr(n, b)


def test_the_earlier_10k_is_found_on_an_older_index_page(
    settings: Settings, calendar: Calendar
) -> None:
    _aapl_with_older_page(settings.raw_dir, page_in_zip=True)
    unpack_text_fixtures(settings.raw_dir, ("AAPL-10-K", "AAPL-10-K-2025", "AAPL-8-K-8.01"))
    r = _report("AAPL", date(2026, 11, 3), Paths.from_settings(settings), calendar)
    removed = [i for i in r.items if i.kind is EvidenceKind.RISK_HEADING_REMOVED]
    assert len(removed) == 10
    assert all(i.compared_to == "0000320193-25-000079" for i in removed)


def test_a_page_missing_from_the_zip_is_named_in_the_note(
    settings: Settings, calendar: Calendar
) -> None:
    _aapl_with_older_page(settings.raw_dir, page_in_zip=False)
    unpack_text_fixtures(settings.raw_dir, ("AAPL-10-K", "AAPL-8-K-8.01"))
    r = _report("AAPL", date(2026, 11, 3), Paths.from_settings(settings), calendar)
    note = next(n for n in r.notes if n.code == "no_previous_annual")
    assert "pages not in the bulk zip: CIK0000320193-submissions-002.json" in note.message


def test_a_filing_that_cannot_be_fetched_is_a_note_not_a_failed_report(
    settings: Settings, calendar: Calendar
) -> None:
    """ADBE's Q3 8-K isn't cached and SEC answers 404: the 10-Q after it is still listed."""
    write_bulk(settings.raw_dir)
    log: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        log.append(request)
        return httpx.Response(404)

    def gateway() -> SecGateway:
        return SecGateway(settings, transport=httpx.MockTransport(handle))

    r = _report("ADBE", date(2026, 9, 10), Paths.from_settings(settings), calendar, sec=gateway)
    assert [i.id for i in r.items if i.kind is EvidenceKind.FILING] == [
        "filing:0000796343-26-000147",
        "filing:0000796343-26-000156",
    ]
    note = next(n for n in r.notes if n.accession == "0000796343-26-000147")
    assert note.code == "not_fetched" and "retried on the next run" in note.message
    assert log, "the gateway was never asked"


def test_a_label_run_without_an_answer_is_failed_and_adds_no_guidance(
    evidence_paths: Paths, calendar: Calendar, tmp_path: Path
) -> None:
    gw = replay_gateway(tmp_path)
    gw.transport = None  # no model: the gateway gives the plain view
    r = _report("ADBE", date(2026, 9, 10), evidence_paths, calendar, labeller=gw)
    assert [lr.status for lr in r.labels] == ["failed"]
    assert r.labels[0].reason
    assert not [i for i in r.items if i.kind is EvidenceKind.GUIDANCE]
    assert any(i.kind is EvidenceKind.PRESS_RELEASE for i in r.items)


def test_a_release_without_a_headline_quotes_its_first_sentence(
    settings: Settings, tmp_path: Path
) -> None:
    folder = tmp_path / "f"
    folder.mkdir()
    (folder / "p.htm").write_text("<p>Item 9.01</p><p>99.1 Press release of Example Corp.</p>")
    (folder / "x.htm").write_text("<p>Example Corp. reported results today. Sales rose.</p>")
    ref = FilingRef("0000000001", "0000000001-26-000001", "8-K", date(2026, 9, 10), None, "p.htm")
    fetched = FetchedFiling(ref, folder, [FetchedDocument("p.htm", "8-K", "8-K"),
                                          FetchedDocument("x.htm", "EX-99.1", "EX-99.1")])  # fmt: skip
    event = FilingEvent(
        cik="0000000001", accession=ref.accession, form="8-K", filing_date=ref.filed,
        accepted_at=datetime(2026, 9, 10, 12, tzinfo=UTC), report_date=None,
        items=("2.02", "9.01"), primary_document="p.htm", description="8-K",
    )  # fmt: skip
    write_bulk(settings.raw_dir)
    company = resolve_company("AAPL", Paths.from_settings(settings))  # any company will do
    out = Collected([], [], [])
    current_report_items(event, fetched, out, when=When(date(2026, 9, 10), "test"),
                         company=company, cfg=CFG, labeller=None)  # fmt: skip
    (item,) = out.items
    assert item.kind is EvidenceKind.PRESS_RELEASE
    assert item.text == "Example Corp. reported results today."
    assert "press_release_no_headline" in {n.code for n in out.notes}
