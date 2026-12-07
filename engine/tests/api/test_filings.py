# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false
"""`GET /api/filings/{ticker}/text` (WT-45): offline, with a reason when there is nothing."""

from pathlib import Path

import orjson
import pytest
from fastapi.testclient import TestClient

from glint.api.routers import filings
from glint.contracts.filing import FilingTextResponse
from glint.core.paths import Paths
from glint.filingtext import mock, service
from glint.filingtext.models import FilingText


def test_synthetic_build_has_no_filings(client: TestClient) -> None:
    r = client.get("/api/filings/syn0097/text")
    assert r.status_code == 200, r.text
    body = FilingTextResponse.model_validate(r.json())
    assert body.ticker == "SYN0097" and body.filing is None
    assert body.null_reason == "synthetic_build"
    assert body.message == "Synthetic companies have no filings."
    assert client.get("/api/filings/nope/text").status_code == 404


def test_reasons_when_nothing_is_on_disk(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    paths = Paths(raw_dir=tmp_path / "raw", db_dir=tmp_path / "data")
    # No SEC bulk download at all: unavailable, and the message says what to run.
    filing, fetched, message = service.cached_filing_text("AAPL", paths)
    assert filing is None and fetched is True
    assert message is not None and "glint ingest sec" in message

    # The filing is known but its documents aren't here: not fetched, never a network call.
    def company(ticker: str, paths: Paths) -> service.Company:
        return service.Company("1", "X", ticker)

    def filing_ref(company: service.Company, paths: Paths, forms: tuple[str, ...]) -> object:
        return type("F", (), {"form": "10-K", "accession": "a-1"})()

    def nothing_cached(raw: Path, filing: object) -> None:
        return None

    monkeypatch.setattr(service, "resolve_company", company)
    monkeypatch.setattr(service, "find_filing", filing_ref)
    monkeypatch.setattr(service, "cached_filing", nothing_cached)
    filing, fetched, message = service.cached_filing_text("AAPL", paths)
    assert filing is None and fetched is False
    assert message == "AAPL's 10-K (a-1) hasn't been fetched yet: run `glint text AAPL` once."


def test_router_maps_the_service_answer(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A real (non-synthetic) build is needed for the service to be asked: pretend this one is.
    monkeypatch.setattr("glint.api.build.Build.synthetic", property(lambda self: False))
    _, sample = mock.response("b")
    assert sample.filing is not None
    answers: dict[str, tuple[FilingText | None, bool, str | None]] = {
        "ok": (sample.filing, True, None),
        "later": (None, False, "run `glint text SYN0097` once."),
        "gone": (None, True, "not in SEC's ticker list"),
    }
    which = {"k": "ok"}
    monkeypatch.setattr(filings, "paths", lambda: Paths(raw_dir=Path("/x"), db_dir=Path("/y")))

    def answer(ticker: str, paths: Paths) -> tuple[FilingText | None, bool, str | None]:
        return answers[which["k"]]

    monkeypatch.setattr(filings, "cached_filing_text", answer)
    got = FilingTextResponse.model_validate(client.get("/api/filings/SYN0097/text").json())
    assert got.filing == sample.filing and got.null_reason is None
    which["k"] = "later"
    assert client.get("/api/filings/SYN0097/text").json()["null_reason"] == "not_fetched"
    which["k"] = "gone"
    assert client.get("/api/filings/SYN0097/text").json()["null_reason"] == "unavailable"


def test_mock_is_a_real_filing_and_regenerates_byte_for_byte(tmp_path: Path) -> None:
    mock.export_mocks(tmp_path / "a", "synthetic")
    mock.export_mocks(tmp_path / "b", "synthetic")
    first = (tmp_path / "a" / mock.MOCK_FILE).read_bytes()
    assert (tmp_path / "b" / mock.MOCK_FILE).read_bytes() == first
    body = FilingTextResponse.model_validate(orjson.loads(first)["AAPL"])
    ft = body.filing
    assert ft is not None and ft.form == "10-K" and ft.company_name == "Apple Inc."
    assert ft.one_liner is not None and ft.risk_headings and ft.sections
    assert ft.url.startswith("https://www.sec.gov/")
