# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false
"""WT-54 step 2: the written pitch, end to end with replayed model answers.

The recordings in `tests/fixtures/llm/pitch_suite_run/` were made live by
`glint llm record glint.pitch.suite:run`; `write_both` here sends exactly those requests (a test
fails on any request without a recording). Planted answers are made by wrapping the replay.
"""

import json
import re
from collections.abc import Iterator
from contextlib import closing
from datetime import UTC, datetime
from decimal import Decimal
from io import BytesIO
from pathlib import Path
from typing import Any

import pytest
from pptx import Presentation

from glint.contracts.enums import Direction, LlmMode, PitchNoteCode
from glint.contracts.pitch import PitchNote
from glint.llm.client import Gateway, PlainReason
from glint.llm.config import GatewayConfig
from glint.llm.gateway import recordings_dir
from glint.llm.grounding import figures as read_figures
from glint.llm.transport import RawResponse, ReplayTransport, Request, Usage
from glint.pitch import service, writer
from glint.pitch.deck import (
    AXIS,
    BOTTOM,
    CHROME,
    NO_PROSE,
    NO_WORDS,
    PROSE,
    SOURCES,
    WORDS,
    build_deck,
    unwritten,
    wordless,
)
from glint.pitch.service import WrittenPitch
from glint.pitch.suite import SuiteWorld, suite_world, write_both
from glint.pitch.writer import MESSAGES, WRITTEN
from glint.research.claims import unresolved
from glint.research.digest import Digest
from glint.research.store import get_digest, get_report
from glint.user.db import UserDatabase
from tests.conftest import make_settings

NOW = datetime(2026, 12, 7, 12, 0, tzinfo=UTC)
SUITE = "pitch_suite_run"
PROMPT_VERSION = "1+rules.2"
NUMBER = re.compile(r"[-−+]?\$?\d[\d,]*(?:\.\d+)?[%xBMKk]?")
INVENTED = "The long case rests on revenue growth of 47.3%, well above the peer median."


@pytest.fixture(scope="module")
def world(tmp_path_factory: pytest.TempPathFactory) -> Iterator[SuiteWorld]:
    with suite_world(tmp_path_factory.mktemp("pitch-suite")) as w:
        yield w


def config(tmp_path: Path, mode: LlmMode = LlmMode.REPLAY) -> GatewayConfig:
    s = make_settings(
        db_dir=tmp_path / "data",
        raw_dir=tmp_path / "raw",
        llm_cache_dir=tmp_path / "llm-cache",
        llm_mode=mode.value,
    )
    return GatewayConfig.resolve(s)


def gateway(tmp_path: Path, transport: Any, mode: LlmMode = LlmMode.REPLAY) -> Gateway:
    """A gateway metering to its own throwaway database (the suite's holds the pitches)."""
    meter = UserDatabase(tmp_path / "meter" / "user.sqlite")
    meter.ensure()
    return Gateway(config(tmp_path, mode), transport, meter, clock=lambda: NOW)


def replay() -> ReplayTransport:
    return ReplayTransport(recordings_dir(SUITE))


def inputs_text(request: Request) -> str:
    """The text of the request's first user turn (where the inputs block is)."""
    first = request["messages"][0]["content"]
    return "".join(b["text"] for b in first if b.get("type") == "text")


class Planted:
    """Replays every recording, except that one section of the long pitch gets `text`."""

    def __init__(self, section: str, text: str) -> None:
        self.inner, self.section, self.text, self.planted = replay(), section, text, 0

    def send(self, request: Request) -> RawResponse:
        body = inputs_text(request)
        if f'"section": "{self.section}"' in body and '"side": "long"' in body:
            self.planted += 1
            return RawResponse(
                model=request["model"],
                text=json.dumps({"text": self.text}),
                stop_reason="end_turn",
                usage=Usage(1_000, 100),
            )
        return self.inner.send(request)


def texts_of(deck: Any) -> list[tuple[str, str]]:
    """(shape name, text) for every text box and table cell of a deck."""
    shapes: list[Any] = [sh for sl in deck.slides for sh in sl.shapes]
    out = [(sh.name, sh.text_frame.text) for sh in shapes if sh.has_text_frame]
    for sh in shapes:  # the comps table's cells are figures too
        if sh.has_table:
            out += [("", c.text_frame.text) for row in sh.table.rows for c in row.cells]
    return out


def flat(text: str) -> str:
    return " ".join(text.split())


def written(tmp_path: Path, world: SuiteWorld, transport: Any) -> list[WrittenPitch]:
    return list(write_both(gateway(tmp_path, transport), world, clock=lambda: NOW))


def report_and_digest(world: SuiteWorld) -> tuple[Any, Digest]:
    with closing(world.user_db.connect()) as con:
        report = get_report(con, world.owner_id, world.report_id)
        digest = get_digest(con, world.owner_id, world.report_id)
    assert report is not None and digest is not None
    return report, digest


def digest_numbers(digest: Digest) -> tuple[set[str], set[Decimal], set[str]]:
    """What the digest states: its numbers as written (for exhibits), the values of its
    displayed figures (for words, read with grounding's figure reader), and its dates.

    Words may restate a negative figure without its sign (an accepted limit of grounding,
    docs/decisions/WT-21.md), and may cite a period or deadline the digest dates a figure by,
    or that date's year alone."""
    said = [f.display for f in digest.figures()] + [f.label for f in digest.figures()]
    said += [fl.question for fl in digest.flags]
    exact = set(NUMBER.findall(" ".join(said)))
    values = {tok.value for d in said for tok in read_figures(d) if not isinstance(tok, str)}
    dates = {f.period_end.isoformat() for f in digest.figures() if f.period_end}
    dates |= {d.isoformat()[:10] for d in (digest.as_of_prices, digest.as_of_fundamentals) if d}
    values |= {Decimal(d[:4]) for d in dates}
    return exact, values, dates


def assert_words_are_the_digests(text: str, digest: Digest) -> None:
    """Every figure in the words is a value the digest displays, or one of its dates."""
    _, values, dates = digest_numbers(digest)
    for tok in read_figures(text):
        if isinstance(tok, str):
            assert tok in dates, (tok, text)
        else:
            assert tok.value in values, (tok.text, text)


# --- the recorded words --------------------------------------------------------------------------


def test_replayed_pitches_have_words_on_the_written_sections(
    tmp_path: Path, world: SuiteWorld
) -> None:
    made = written(tmp_path, world, replay())
    assert [w.pitch.direction.value for w in made] == ["long", "short"]
    for w in made:
        p = w.pitch
        assert p.prompt_version == PROMPT_VERSION
        by_key = {s.key: s for s in p.sections}
        assert all(by_key[k].text for k in WRITTEN), [k for k in WRITTEN if not by_key[k].text]
        assert by_key["valuation"].text is None and by_key["sizing"].text is None  # figures only
        assert all(s.note is None for s in p.sections)  # words where asked, figures-only elsewhere
        assert w.writing.empty == []
        assert w.writing.cost_usd == pytest.approx(sum(s.cost_usd for s in w.writing.sections))
        assert all(s.grounding is not None and s.grounding.passed for s in w.writing.sections)
        with closing(world.user_db.connect()) as con:
            assert service.get_pitch(con, world.owner_id, p.id) == p  # stored as made


def test_every_figure_in_the_words_is_the_digests(tmp_path: Path, world: SuiteWorld) -> None:
    _, digest = report_and_digest(world)
    for w in written(tmp_path, world, replay()):
        for s in w.pitch.sections:
            if not s.text:
                continue
            assert unresolved(s.text, digest) == [], (s.key, s.text)
            assert_words_are_the_digests(s.text, digest)


def test_the_deck_read_back_holds_only_digest_figures_words_included(
    tmp_path: Path, world: SuiteWorld
) -> None:
    report, digest = report_and_digest(world)
    exact, _, _ = digest_numbers(digest)
    years = {f"FY{f.period_end.year}" for f in digest.figures() if f.period_end}
    for w in written(tmp_path, world, replay()):
        p = w.pitch
        deck = Presentation(BytesIO(build_deck(p, report, digest)))
        texts = texts_of(deck)
        # Every written section has a slide now, words included.
        assert len(deck.slides) == 2 + len(p.sections) - len(unwritten(p))
        prose = [flat(t) for name, t in texts if name == PROSE]
        # The deck's words are the checked words, every paragraph of them, unchanged.
        assert sorted(prose) == sorted(flat(s.text) for s in p.sections if s.text)
        every = [t for _, t in texts]
        assert any(WORDS in t for t in every) and not any(NO_PROSE in t for t in every)
        for name, t in texts:
            if name == AXIS:
                assert t in years, t
            elif name == PROSE:
                assert unresolved(t, digest) == [], t
                assert_words_are_the_digests(t, digest)
            elif name not in {CHROME, SOURCES}:
                body = t.replace(p.ticker, "").replace(digest.company.name, "")
                for n in NUMBER.findall(body):
                    assert n in exact, (n, t)


def test_long_words_never_push_an_exhibit_onto_the_source_line(
    tmp_path: Path, world: SuiteWorld
) -> None:
    """Words long enough to leave less than a tile row: the figures stay in the report (the
    source line names it) instead of a row drawn over the source line or off the slide."""
    report, digest = report_and_digest(world)
    long_words = ("Revenue grew while the margin held. " * 60)[:1950]  # 15 lines at PROSE_PT
    below: list[tuple[str, str, int, str, str, float, float]] = []
    for w in written(tmp_path, world, replay()):
        for case, words in (("as written", None), ("long", long_words)):
            p = w.pitch
            if words is not None:
                sections = [
                    s.model_copy(update={"text": words}) if s.text else s for s in p.sections
                ]
                p = p.model_copy(update={"sections": sections})
            deck = Presentation(BytesIO(build_deck(p, report, digest)))
            for n, slide in enumerate(list(deck.slides)[1:-1], start=2):  # section slides
                shapes: list[Any] = list(slide.shapes)
                for sh in shapes:
                    top, end = sh.top / EMU, (sh.top + sh.height) / EMU
                    if case == "long" and sh.name == AXIS:  # bars squeezed under their title
                        below.append((p.direction, case, n, sh.name, "a chart", top, end))
                    if sh.name.startswith("glint:") or top >= FOOTER:
                        continue  # the words, the source line, the deck's chrome, the footer
                    if end > BOTTOM + 0.01:
                        text = sh.text_frame.text[:30] if sh.has_text_frame else ""
                        below.append((p.direction, case, n, sh.name, text, top, end))
    assert below == [], "\n".join(map(str, below))


EMU = 914_400  # per inch
FOOTER = 6.9  # the footer's rule; the page furniture under it isn't an exhibit


# --- the plain view, when words can't be kept -----------------------------------------------------


def test_a_planted_invented_number_is_rejected_and_the_section_keeps_only_figures(
    tmp_path: Path, world: SuiteWorld
) -> None:
    transport = Planted("thesis", INVENTED)
    long, short = written(tmp_path, world, transport)
    assert transport.planted == 2  # the answer, then the one retry
    thesis = next(s for s in long.writing.sections if s.key == "thesis")
    assert thesis.text is None and thesis.plain_reason == PlainReason.GROUNDING_FAILED.value
    assert thesis.message == MESSAGES[PlainReason.GROUNDING_FAILED]
    assert thesis.grounding is not None and thesis.grounding.attempts == 2
    assert any("invented number 47.3%" in r for r in thesis.grounding.reasons)
    p = long.pitch
    by_key = {s.key: s for s in p.sections}
    assert by_key["thesis"].text is None and by_key["thesis"].claim_ids  # figures stay
    assert all(by_key[k].text for k in WRITTEN if k != "thesis")
    assert p.prompt_version == PROMPT_VERSION and wordless(p) == [by_key["thesis"]]
    # The reason is stored on the section, as the writer gave it.
    assert by_key["thesis"].note == PitchNote(
        code=PitchNoteCode.GROUNDING_FAILED, message=MESSAGES[PlainReason.GROUNDING_FAILED]
    )
    assert all(by_key[k].note is None for k in WRITTEN if k != "thesis")
    assert "47.3" not in p.model_dump_json()
    assert all(s.text for s in short.pitch.sections if s.key in WRITTEN)  # untouched
    # The deck keeps the thesis slide with its figures and says the words weren't used.
    report, digest = report_and_digest(world)
    every = [t for _, t in texts_of(Presentation(BytesIO(build_deck(p, report, digest))))]
    assert any(f"{NO_WORDS} Thesis." in t for t in every)
    assert not any("47.3" in t for t in every)


def test_words_whose_figures_resolve_to_no_claim_are_not_kept(
    tmp_path: Path, world: SuiteWorld, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The second check after grounding (as the research narrative has): a figure that passed
    grounding but resolves to no claim drops the section's words, saying which figure."""

    def fake(text: str, digest: Digest) -> list[str]:
        return ["9.9%"] if text.startswith("The long case rests") else []

    monkeypatch.setattr(writer, "unresolved", fake)
    long, _ = written(tmp_path, world, replay())
    thesis = next(s for s in long.writing.sections if s.key == "thesis")
    assert thesis.text is None and thesis.plain_reason == "unresolved"
    assert thesis.message is not None and "9.9%" in thesis.message
    stored = next(s for s in long.pitch.sections if s.key == "thesis")
    assert stored.text is None and stored.note is not None
    assert stored.note.code is PitchNoteCode.UNRESOLVED and stored.note.message == thesis.message


def test_without_a_key_the_pitch_is_plain_and_still_exports(
    tmp_path: Path, world: SuiteWorld
) -> None:
    gw = gateway(tmp_path, None, LlmMode.LIVE)  # live mode and no key: no transport at all
    with closing(world.user_db.connect()) as con:
        w = service.write_pitch(
            con, world.owner_id, world.report_id, Direction.LONG, prices=None,
            gateway=gw, tickers=lambda t: t in world.known, clock=lambda: NOW,
        )  # fmt: skip
    assert w.pitch.prompt_version is None and all(s.text is None for s in w.pitch.sections)
    assert [s.plain_reason for s in w.writing.sections] == ["no_api_key"] * len(WRITTEN)
    codes = {s.key: s.note.code if s.note else None for s in w.pitch.sections}
    assert all(codes[k] is PitchNoteCode.NO_API_KEY for k in WRITTEN)
    assert len(w.writing.completions) == 1  # asked once, then stopped: the reason is the same
    report, digest = report_and_digest(world)
    texts = texts_of(Presentation(BytesIO(build_deck(w.pitch, report, digest))))
    every = [t for _, t in texts]
    assert any(NO_PROSE in t for t in every) and not any(WORDS in t for t in every)
    assert not any(name == PROSE for name, _ in texts)
