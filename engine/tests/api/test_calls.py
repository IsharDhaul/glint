"""`/api/calls…` (WT-28) and the PLAN.md §4.6 fiction rules, API side:

- every response about a fictional call carries `fictional: true` (rule 3);
- real company pages never get a transcript: no route takes a ticker or CIK, a non-fictional id
  is a 404 saying there is no transcript source yet, and the company and search routes never
  mention a fictional company (rule 4);
- the transcript is served in the vendor shape: participants, prepared remarks, Q&A (rule 5).
"""

# Starlette's TestClient is untyped without the optional httpx2 package.
# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false
from pathlib import Path
from typing import Any, cast

import duckdb
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from glint.api.app import create_app
from glint.api.build import BuildManager
from glint.calls import corpus as corpus_io
from glint.calls.classifier import classified_dir, save_classification
from glint.calls.fiction import COMPANIES
from glint.calls.generator import generate
from glint.contracts.calls import CallResponse, StressResponse
from glint.core.paths import Paths
from glint.user.db import UserDatabase
from tests.calls.test_classified_read import saved

SEED = 7
DEMO = "fict-03-2026q3"
STRESSED = "fict-02-2026q3"  # seed 7


def _client(tmp_path: Path, db_dir: Path, with_corpus: bool = True) -> TestClient:
    raw = tmp_path / "raw"
    if with_corpus:
        corpus_io.write(generate(SEED), raw / "calls" / "fictional")
    manager = BuildManager(Paths(raw_dir=raw, db_dir=db_dir))
    return TestClient(create_app(manager, user_db=UserDatabase(tmp_path / "user.sqlite")))


@pytest.fixture
def client(tmp_path: Path, small_data_dir: Path) -> TestClient:
    return _client(tmp_path, small_data_dir)


def _fictional_everywhere(body: Any) -> None:
    """Every object that looks like a call or a read says fictional: true."""
    if isinstance(body, dict):
        if "call_id" in body or "company_id" in body:
            assert body.get("fictional") is True, body.keys()
        for v in body.values():
            _fictional_everywhere(v)
    elif isinstance(body, list):
        for v in body:
            _fictional_everywhere(v)


def test_list_has_every_fictional_call(client: TestClient) -> None:
    r = client.get("/api/calls")
    assert r.status_code == 200
    body = r.json()
    assert body["build_id"] == "syn-small"
    calls = body["calls"]
    assert len(calls) == 96
    assert all(c["id"].startswith("fict-") and c["company_id"].startswith("fict-") for c in calls)
    assert all(
        set(c) == {"id", "company_id", "company_name", "quarter", "call_date", "fictional"}
        for c in calls
    )
    _fictional_everywhere(body)


def test_one_call_in_the_vendor_shape(client: TestClient) -> None:
    r = client.get(f"/api/calls/{DEMO}")
    assert r.status_code == 200
    body = r.json()
    _fictional_everywhere(body)
    call = CallResponse.model_validate(body).call
    assert call.id == DEMO and call.company_name == "Tessaly Robotics"
    assert {p.side for p in call.participants} == {"operator", "management", "analyst"}
    assert set(body["call"]["participants"][0]) == {"name", "role", "side"}
    assert set(body["call"]["segments"][0]) == {"order", "section", "speaker", "text"}
    assert [s.section for s in call.segments][:2] == ["prepared", "prepared"]
    assert call.segments[-1].section == "qa"
    assert "Fictional transcript" in call.segments[0].text


def test_stress_read(client: TestClient) -> None:
    r = client.get(f"/api/calls/{STRESSED}/stress")
    assert r.status_code == 200
    body = r.json()
    _fictional_everywhere(body)
    read = StressResponse.model_validate(body).read
    assert read.agent_visible is False and body["read"]["agent_visible"] is False
    assert read.call_id == STRESSED and read.history_calls == 7
    assert read.detector_version.startswith("glint-stress/1+lexicons.")
    assert read.non_answer_rate is None
    hedging_qa = next(f for f in read.features if f.name == "hedging" and f.section == "qa")
    assert hedging_qa.percentile == 1.0
    call = CallResponse.model_validate(client.get(f"/api/calls/{STRESSED}").json()).call
    for e in read.evidence:
        assert call.segments[e.segment_order].text[e.start : e.end] == e.text


def test_reads_are_the_same_every_time(client: TestClient) -> None:
    a = client.get(f"/api/calls/{DEMO}/stress").json()
    b = client.get(f"/api/calls/{DEMO}/stress").json()
    assert a == b


def test_early_calls_say_not_enough_history(client: TestClient) -> None:
    read = client.get("/api/calls/fict-03-2025q1/stress").json()["read"]
    assert read["history_calls"] == 1
    for f in read["features"]:
        assert f["percentile"] is None
        assert f["note"]["code"] == "INSUFFICIENT_HISTORY"


@pytest.mark.parametrize(
    "not_fictional",
    ["ADBE", "AAPL-2026q3", "0000320193", "adbe-2026q3", "fict-3-2026q3", "FICT-03-2026Q3"],
)
@pytest.mark.parametrize("suffix", ["", "/stress"])
def test_a_real_company_never_gets_a_transcript(
    client: TestClient, not_fictional: str, suffix: str
) -> None:
    r = client.get(f"/api/calls/{not_fictional}{suffix}")
    assert r.status_code == 404
    assert r.json()["error"] == "NOT_FOUND"
    assert "No transcript source yet" in r.json()["message"]


def test_an_unknown_fictional_call_is_a_plain_404(client: TestClient) -> None:
    r = client.get("/api/calls/fict-03-2031q1")
    assert r.status_code == 404
    assert r.json()["message"] == "No fictional call fict-03-2031q1"


def test_no_calls_route_takes_a_ticker_or_cik(client: TestClient) -> None:
    paths = cast(FastAPI, client.app).openapi()["paths"]
    for path, ops in paths.items():
        if not path.startswith("/api/calls"):
            continue
        assert "{ticker}" not in path and "{cik}" not in path
        for op in ops.values():
            names = {p["name"] for p in op.get("parameters", [])}
            assert not names & {"ticker", "cik"}, path
    # an unknown query parameter changes nothing: still only fiction
    listed = client.get("/api/calls", params={"ticker": "ADBE", "cik": "0000796343"}).json()
    assert len(listed["calls"]) == 96


def test_company_and_search_routes_never_mention_fiction(
    client: TestClient, small_data_dir: Path
) -> None:
    """With the corpus present, a real (here synthetic) company's page and the search box carry
    no fictional id or name."""
    db = small_data_dir / "builds" / "syn-small.duckdb"
    with duckdb.connect(str(db), read_only=True) as con:
        rows: list[tuple[str]] = con.execute(
            "SELECT primary_ticker FROM companies WHERE primary_ticker IS NOT NULL"
            " ORDER BY primary_ticker LIMIT 20"
        ).fetchall()
    tickers = [r[0] for r in rows]
    assert len(tickers) == 20
    words = [c.name.split()[0] for c in COMPANIES]
    for t in tickers:
        text = client.get(f"/api/companies/{t}").text
        assert "fict-" not in text and "Fictional" not in text
        assert not any(w in text for w in words)
    for c in COMPANIES:
        found = client.get("/api/search", params={"q": c.name.split()[0]}).json()
        assert "fict-" not in str(found)
        assert c.name not in str(found)


def test_without_a_corpus_the_list_is_empty_and_calls_say_how(
    tmp_path: Path, small_data_dir: Path
) -> None:
    client = _client(tmp_path, small_data_dir, with_corpus=False)
    assert client.get("/api/calls").json()["calls"] == []
    r = client.get(f"/api/calls/{DEMO}")
    assert r.status_code == 404 and "glint calls synth" in r.json()["message"]


def test_without_a_build_calls_still_serve(tmp_path: Path) -> None:
    client = _client(tmp_path, tmp_path / "empty-data")
    r = client.get(f"/api/calls/{DEMO}")
    assert r.status_code == 200 and r.json()["build_id"] is None


def test_an_unreadable_corpus_is_a_503_not_a_crash(tmp_path: Path, small_data_dir: Path) -> None:
    from glint.api.routers import calls as calls_router  # noqa: PLC0415

    calls_router._cache = calls_router.CorpusCache()  # pyright: ignore[reportPrivateUsage]
    client = _client(tmp_path, small_data_dir)
    (tmp_path / "raw" / "calls" / "fictional" / "calls" / f"{DEMO}.json").unlink()
    r = client.get(f"/api/calls/{DEMO}")
    assert r.status_code == 503
    assert "glint calls synth" in r.json()["message"]


def test_stress_read_uses_labels_saved_for_that_transcript(
    tmp_path: Path, small_data_dir: Path
) -> None:
    """WT-30: saved question labels bring the non-answer rate; no model is called."""
    corpus = generate(SEED)
    raw = tmp_path / "raw"
    folder = raw / "calls" / "fictional"
    corpus_io.write(corpus, folder)
    labels = saved(corpus, STRESSED)
    save_classification(classified_dir(folder), labels)
    manager = BuildManager(Paths(raw_dir=raw, db_dir=small_data_dir))
    client = TestClient(create_app(manager, user_db=UserDatabase(tmp_path / "user.sqlite")))
    body = client.get(f"/api/calls/{STRESSED}/stress").json()
    _fictional_everywhere(body)
    read = StressResponse.model_validate(body).read
    assert read.non_answer_rate is not None and read.non_answer_rate == labels.non_answer_rate
    assert body["read"]["agent_visible"] is False
    assert [q.model_dump() for q in read.questions] == [q.model_dump() for q in labels.questions]
    other = StressResponse.model_validate(client.get(f"/api/calls/{DEMO}/stress").json()).read
    assert other.non_answer_rate is None and other.questions == []
