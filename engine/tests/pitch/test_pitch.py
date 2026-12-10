# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false
"""WT-32: a pitch is an export of its report. Every number in the deck is the digest's."""

import re
from contextlib import closing
from io import BytesIO
from pathlib import Path
from typing import Any

import duckdb
import orjson
import pytest
from fastapi.testclient import TestClient
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE

from glint.api.app import create_app
from glint.api.search import SearchIndex
from glint.contracts.enums import Direction, PitchNoteCode
from glint.contracts.pitch import PitchListResponse, PitchResponse
from glint.core.paths import Paths
from glint.fixtures import synthetic
from glint.fund import engine
from glint.fund import store as funds
from glint.fund.prices import PriceBook
from glint.llm import format as fmt
from glint.pitch import mock, service
from glint.pitch.deck import (
    AXIS,
    CHROME,
    NO_PROSE,
    SOURCES,
    SYNTHETIC,
    build_deck,
    side,
    unwritten,
)
from glint.pitch.writer import WRITTEN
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
    # The plain pitch says why the written sections have no words; figures-only ones say nothing.
    for s in p.sections:
        if s.key in WRITTEN:
            assert s.note is not None and s.note.code is PitchNoteCode.NOT_REQUESTED, s.key
        else:
            assert s.note is None, s.key


def test_a_pitch_stored_before_notes_reads_them_null(world) -> None:  # type: ignore[no-untyped-def]
    user_db, owner, report_id, prices, _, _ = world
    with closing(user_db.connect()) as con:
        p = service.make_pitch(con, owner, report_id, Direction.LONG, prices=prices)
        old = [
            {k: v for k, v in s.model_dump(mode="json").items() if k != "note"} for s in p.sections
        ]
        con.execute(
            "INSERT INTO pitches (id, owner_id, report_id, ticker, direction, content_json,"
            " sizing_json, prompt_version, created_at)"
            " SELECT 'old-' || id, owner_id, report_id, ticker, direction, ?, sizing_json,"
            " prompt_version, created_at FROM pitches WHERE id = ?",
            (orjson.dumps(old).decode(), p.id),
        )
        read = service.get_pitch(con, owner, f"old-{p.id}")
    assert read is not None and all(s.note is None for s in read.sections)
    assert [s.claim_ids for s in read.sections] == [s.claim_ids for s in p.sections]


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
    # What the digest displays: every figure's own text, and the build's own peer rule.
    said = [f.display for f in digest.figures()] + [f.label for f in digest.figures()]
    said += [fl.question for fl in digest.flags]
    allowed = set(NUMBER.findall(" ".join(said)))
    years = {f"FY{f.period_end.year}" for f in digest.figures() if f.period_end}
    for p in pitches:
        assert p is not None
        deck = Presentation(BytesIO(build_deck(p, report, digest)))
        shapes: list[Any] = [sh for sl in deck.slides for sh in sl.shapes]
        texts = [(sh.name, sh.text_frame.text) for sh in shapes if sh.has_text_frame]
        for sh in shapes:  # the comps table's cells are figures too
            if sh.has_table:
                texts += [("", c.text_frame.text) for row in sh.table.rows for c in row.cells]
        # A cover, a slide per section that has something to show, and the sources.
        assert len(deck.slides) == 2 + len(p.sections) - len(unwritten(p))
        every = [t for _, t in texts]
        assert not any("investment advice" in t or "Paper money only" in t for t in every)
        assert any(NO_PROSE in t for t in every) and any("Not written yet" in t for t in every)
        if digest.company.kind == "synthetic":  # illustrative content is labelled on every slide
            assert sum(SYNTHETIC in t for t in every) == len(deck.slides)
        ok = set(allowed)
        if p.sizing is not None:  # the checker's own numbers
            ok |= set(NUMBER.findall(fmt.format_frac(p.sizing.max_size))) | {
                str(p.sizing.mandate_version)
            }
        for name, t in texts:
            if name == AXIS:
                assert t in years, t
                continue
            if name in {CHROME, SOURCES}:  # page numbers, dates, ids: the deck's own furniture
                continue
            # The company's ticker and name are its identity, not figures (synthetic ones hold digits).
            body = t
            for ident in (p.ticker, digest.company.name):
                body = body.replace(ident, "")
            for n in NUMBER.findall(body):
                assert n in ok, (n, t)


def test_the_deck_has_the_exhibits_an_analyst_expects(world) -> None:  # type: ignore[no-untyped-def]
    user_db, owner, report_id, *_ = world
    with closing(user_db.connect()) as con:
        report, digest = get_report(con, owner, report_id), get_digest(con, owner, report_id)
        p = service.get_pitch(con, owner, service.list_pitches(con, owner)[0].id)
    assert report is not None and digest is not None and p is not None
    deck = Presentation(BytesIO(build_deck(p, report, digest)))
    slides: list[list[Any]] = [list(sl.shapes) for sl in deck.slides]
    text = [" ".join(sh.text_frame.text for sh in sl if sh.has_text_frame) for sl in slides]
    assert "Stock pitch" in text[0] and f"{side(p.direction)} {p.ticker}" in text[0]
    by_title = {key: next(t for t in text if f"{title}: " in t) for key, title in service.SECTIONS
                if any(f"{title}: " in t for t in text)}  # fmt: skip
    # Thesis: a revenue exhibit with a labelled bar per fiscal year in the report.
    revenue = [f for f in digest.figures() if f.key.startswith("history.revenue_ttm.") and f.value]
    assert len(revenue) >= 2 and "Revenue by fiscal year" in by_title["thesis"]
    assert all(f.display in by_title["thesis"] for f in revenue)
    # Variant view: a real table of the company against its peer median.
    tables = [sh.table for sl in slides for sh in sl if sh.has_table]
    assert len(tables) == 1 and tables[0].cell(0, 1).text_frame.text == p.ticker
    assert tables[0].cell(0, 2).text_frame.text == "Peer median"
    # Risks: the build's own flag questions, word for word. Sources close the deck.
    assert all(fl.question in by_title["risks"] for fl in digest.flags[:3])
    assert "Sources and method" in text[-1] and digest.build_id in text[-1]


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
    assert len(Presentation(BytesIO(deck.content)).slides) == 7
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


def _colours(deck: Any) -> tuple[set[str], set[str]]:
    """Every fill (slide backgrounds, shapes, table cells) and every text colour in a deck, as hex."""
    fills: set[str] = set()
    text: set[str] = set()

    def runs(frame: Any) -> None:
        for para in frame.paragraphs:
            for run in para.runs:
                if run.font.color and run.font.color.type is not None:
                    text.add(str(run.font.color.rgb))

    for slide in deck.slides:
        fills.add(str(slide.background.fill.fore_color.rgb))
        for sh in slide.shapes:
            if sh.has_text_frame:
                runs(sh.text_frame)
            if sh.has_table:
                for row in sh.table.rows:
                    for cell in row.cells:
                        fills.add(str(cell.fill.fore_color.rgb))
                        runs(cell.text_frame)
            elif sh.shape_type == MSO_SHAPE_TYPE.AUTO_SHAPE and sh.fill.type is not None:
                fills.add(str(sh.fill.fore_color.rgb))
    return fills, text


def test_the_deck_wears_dunes_paper(world) -> None:  # type: ignore[no-untyped-def]
    """DUNE.md §3: sand ground, dark ink, bronze and copper bars; no Lamplight green or gold."""
    user_db, owner, report_id, *_ = world
    with closing(user_db.connect()) as con:
        report, digest = get_report(con, owner, report_id), get_digest(con, owner, report_id)
        p = service.get_pitch(con, owner, service.list_pitches(con, owner)[0].id)
    assert report is not None and digest is not None and p is not None
    deck = Presentation(BytesIO(build_deck(p, report, digest)))
    fills, text = _colours(deck)
    paper, ink, bronze, copper = "EDE3CF", "1C1611", "7A4E2A", "C98A52"
    assert {paper, ink, bronze, copper} <= fills, fills
    # Only the four and their tints (ink over paper, paper over ink): no other hue.
    assert fills <= {paper, ink, bronze, copper, "E0D7C4", "C3BAA9", "B2AA9A"}, fills
    assert text <= {ink, paper, bronze, copper, "574F46", "B2AA9A"}, text
    for old in ("1F3D2B", "B08D2E", "16261C", "0C1711", "F2EBD9"):  # Lamplight's paper
        assert old not in fills | text, old
    # Copper is a fill and the cover's accent; on the sand it is never text (2.3:1).
    pages: list[list[Any]] = [list(sl.shapes) for sl in deck.slides][1:]
    for shapes in pages:
        for sh in shapes:
            if sh.has_text_frame:
                for para in sh.text_frame.paragraphs:
                    for run in para.runs:
                        if run.text.strip() and run.font.color and run.font.color.type is not None:
                            assert str(run.font.color.rgb) != copper, run.text


def test_no_slide_says_investment_advice(world) -> None:  # type: ignore[no-untyped-def]
    """DUNE.md D6: the deck carries no disclaimer line; provenance labels stay (D7)."""
    user_db, owner, report_id, *_ = world
    with closing(user_db.connect()) as con:
        report, digest = get_report(con, owner, report_id), get_digest(con, owner, report_id)
        p = service.get_pitch(con, owner, service.list_pitches(con, owner)[0].id)
    assert report is not None and digest is not None and p is not None
    deck = Presentation(BytesIO(build_deck(p, report, digest)))
    shapes: list[Any] = [sh for sl in deck.slides for sh in sl.shapes]
    every = " ".join(sh.text_frame.text for sh in shapes if sh.has_text_frame)
    lowered = every.lower()
    for gone in ("investment advice", "educational tool", "paper money only"):
        assert gone not in lowered
    assert SYNTHETIC in every  # the synthetic label stays
