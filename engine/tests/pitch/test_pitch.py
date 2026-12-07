# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false
"""WT-32: a pitch is an export of its report. Every number in the deck is the digest's."""

import re
from contextlib import closing
from io import BytesIO
from pathlib import Path
from typing import Any

import duckdb
import pytest
from fastapi.testclient import TestClient
from pptx import Presentation

from glint.agents.inputs import claims_view
from glint.api.app import create_app
from glint.api.search import SearchIndex
from glint.contracts.enums import Direction
from glint.contracts.pitch import PitchListResponse, PitchResponse
from glint.core.paths import Paths
from glint.fixtures import synthetic
from glint.fund import engine
from glint.fund import store as funds
from glint.fund.prices import PriceBook
from glint.llm import format as fmt
from glint.pitch import mock, service
from glint.pitch.deck import DISCLAIMER, NO_PROSE, build_deck
from glint.research.service import report_on_build
from glint.research.store import get_digest, get_report
from glint.user.db import UserDatabase

NUMBER = re.compile(r"[-−+]?\$?\d[\d,]*(?:\.\d+)?[%xBMKk]?")


@pytest.fixture(scope="module")
def world(tmp_path_factory: pytest.TempPathFactory):  # type: ignore[no-untyped-def]
    tmp = tmp_path_factory.mktemp("pitch")
    db_path, build = synthetic.run(60, 7, Paths(raw_dir=tmp / "raw", db_dir=tmp / "data"), None)
    ticker = build.companies[0].ticker
    user_db = UserDatabase(tmp / "user.sqlite")
    owner = user_db.ensure().id
    con = duckdb.connect(str(db_path), read_only=True)  # the price book reads bars lazily
    made = report_on_build(
        con, ticker, build_id="b", synthetic=True, index=SearchIndex.from_connection(con),
        paths=Paths(raw_dir=tmp / "raw", db_dir=tmp), user_db=user_db, gateway=None, no_llm=True,
    )  # fmt: skip
    yield user_db, owner, made.report.id, PriceBook.from_build(con, "b"), ticker, db_path
    con.close()


def test_without_a_fund_there_is_no_size_and_sections_hold_the_reports_claims(world) -> None:  # type: ignore[no-untyped-def]
    user_db, owner, report_id, prices, ticker, _ = world
    with closing(user_db.connect()) as con:
        p = service.make_pitch(con, owner, report_id, Direction.LONG, prices=prices)
        report = get_report(con, owner, report_id)
        assert service.get_pitch(con, owner, p.id) == p
    assert report is not None and p.ticker == ticker and p.sizing is None
    assert [s.key for s in p.sections] == [k for k, _ in service.SECTIONS]
    assert p.prompt_version is None and all(s.text is None for s in p.sections)
    ids = {c.id for c in report.claims}
    assert all(i in ids for s in p.sections for i in s.claim_ids)
    by_key = {s.key: s for s in p.sections}
    assert by_key["thesis"].claim_ids and by_key["valuation"].claim_ids
    assert by_key["sizing"].claim_ids == [] and by_key["change_our_mind"].claim_ids == []


def test_sizing_comes_from_the_limit_checker_and_shorts_cant_be_acted_on(world) -> None:  # type: ignore[no-untyped-def]
    user_db, owner, report_id, prices, _, _ = world
    with closing(user_db.connect()) as con:
        fund = funds.start(con, owner, inception=prices.latest)
        engine.advance(con, owner, fund.id, prices, prices.latest)
        long = service.make_pitch(con, owner, report_id, Direction.LONG, prices=prices)
        short = service.make_pitch(con, owner, report_id, Direction.SHORT, prices=prices)
        listed = service.list_pitches(con, owner)
    assert long.sizing is not None and long.sizing.fund_can_act
    # An all-cash fund: the single-name limit is what binds.
    assert 0 < long.sizing.max_size <= 0.15 + 1e-9
    assert short.sizing is not None and not short.sizing.fund_can_act and short.sizing.max_size == 0
    assert {p.id for p in listed} >= {long.id, short.id}


def test_every_number_in_the_deck_is_the_digests(world) -> None:  # type: ignore[no-untyped-def]
    user_db, owner, report_id, *_ = world
    with closing(user_db.connect()) as con:
        report, digest = get_report(con, owner, report_id), get_digest(con, owner, report_id)
        pitches = [service.get_pitch(con, owner, s.id) for s in service.list_pitches(con, owner)]
    assert report is not None and digest is not None
    allowed = set(NUMBER.findall(" ".join(claims_view(digest).values())))
    for p in pitches:
        assert p is not None
        deck = Presentation(BytesIO(build_deck(p, report, digest)))
        shapes: list[Any] = [sh for sl in deck.slides for sh in sl.shapes]
        texts = [sh.text_frame.text for sh in shapes if sh.has_text_frame]
        assert len(deck.slides) == 1 + len(service.SECTIONS)
        assert any(DISCLAIMER in t for t in texts) and any(NO_PROSE in t for t in texts)
        ok = set(allowed)
        if p.sizing is not None:  # the checker's own numbers, and the count of figures left out
            ok |= set(NUMBER.findall(fmt.format_frac(p.sizing.max_size))) | {
                str(p.sizing.mandate_version)
            }
        for t in texts:
            # The company's ticker and name are its identity, not figures (synthetic ones hold digits).
            body = re.sub(r"And \d+ more in the report\.", "", t)
            for name in (p.ticker, digest.company.name):
                body = body.replace(name, "")
            for n in NUMBER.findall(body):
                assert n in ok, (n, t)


def test_api_makes_reads_lists_and_exports(world, db_dir: Path) -> None:  # type: ignore[no-untyped-def]
    user_db, _, report_id, _, ticker, db_path = world
    synthetic.run(60, 7, Paths.from_settings(), None)  # the app's current build
    client = TestClient(create_app(user_db=user_db))
    made = client.post("/api/pitches", json={"report_id": report_id, "direction": "long"})
    assert made.status_code == 200, made.text
    pitch = PitchResponse.model_validate(made.json()).pitch
    assert pitch.ticker == ticker
    assert (
        PitchResponse.model_validate(client.get(f"/api/pitches/{pitch.id}").json()).pitch == pitch
    )
    listed = PitchListResponse.model_validate(client.get("/api/pitches").json())
    assert listed.pitches[0].id == pitch.id
    deck = client.get(f"/api/pitches/{pitch.id}/deck.pptx")
    assert deck.status_code == 200 and deck.headers["content-type"].startswith(
        "application/vnd.openxmlformats"
    )
    assert len(Presentation(BytesIO(deck.content)).slides) == 8
    assert client.get("/api/pitches/nope").status_code == 404
    assert client.get("/api/pitches/nope/deck.pptx").status_code == 404
    bad = client.post("/api/pitches", json={"report_id": "nope", "direction": "long"})
    assert bad.status_code == 404
    assert db_path.exists()


def test_mock_pitches_regenerate_byte_for_byte(world, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    *_, ticker, db_path = world
    mock.export_mocks(db_path, ticker, tmp_path / "a")
    mock.export_mocks(db_path, ticker, tmp_path / "b")
    first = (tmp_path / "a" / mock.MOCK_FILE).read_bytes()
    assert (tmp_path / "b" / mock.MOCK_FILE).read_bytes() == first
    assert b"mock-pitch-long" in first and b"mock-pitch-short" in first
