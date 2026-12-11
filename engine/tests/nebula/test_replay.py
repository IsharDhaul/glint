"""`nebula_chat_suite` replayed through the loop: the recorded model's rounds, the real tools,
the two committed worlds. A missing recording fails (a request changed: record the suite again)."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from typer.testing import CliRunner

from glint.agents.mock import replay_config
from glint.cli import app
from glint.contracts.enums import ChatItemKind
from glint.contracts.nebula import ChatAnswer, ConversationItem
from glint.llm import grounding
from glint.llm.client import Gateway
from glint.llm.gateway import recordings_dir
from glint.llm.transport import ReplayTransport
from glint.nebula import cli as nebula_cli
from glint.nebula import loop, store, suite
from glint.user.db import UserDatabase

runner = CliRunner()


def replay(tmp_path: Path) -> Gateway:
    return Gateway(
        replay_config(tmp_path),
        ReplayTransport(recordings_dir(suite.SUITE)),
        UserDatabase(tmp_path / "gateway.sqlite"),
    )


@pytest.fixture
def frozen_session(tmp_path: Path) -> Iterator[suite.Session]:
    with suite.session(replay(tmp_path), "frozen", tmp_path / "frozen") as s:
        yield s


@pytest.fixture
def synthetic_session(tmp_path: Path) -> Iterator[suite.Session]:
    with suite.session(replay(tmp_path), "synthetic", tmp_path / "synthetic") as s:
        yield s


def held(s: suite.Session, key: str) -> list[ConversationItem]:
    _, rows = s.read(s.run(key))
    return [store.item(r) for r in rows]


def answer_of(items: list[ConversationItem]) -> ChatAnswer:
    end = items[-1]
    assert end.answer is not None, end.plain
    return end.answer


def figures(items: list[ConversationItem]) -> dict[str, str]:
    return {f.id: f.text for i in items if i.tool_result for f in i.tool_result.figures}


def test_the_roic_question_answers_with_the_figure_its_formula_and_its_accession(
    frozen_session: suite.Session,
) -> None:
    items = held(frozen_session, "roic")
    first = next(i for i in items if i.kind is ChatItemKind.ANSWER)
    assert first.answer is not None
    answer = first.answer
    tools = [i.tool_call.tool for i in items if i.tool_call and i.turn_id == first.turn_id]
    assert tools == ["find_company", "explain_metric"]
    # The figure, as the tool printed it, cited by its id.
    traced = next(i.tool_result for i in items if i.tool_result and i.tool_result.figures)
    roic = traced.figures[0]
    assert roic.metric_id == "roic" and roic.text == "59.4%" and "59.4%" in answer.text
    assert roic.id in answer.cites
    # Its accession travels with the cited figure (the page and the CLI show it under Sources).
    assert roic.accession == "0000796343-26-000156"
    # Its formula, in the tool's words.
    assert "average invested capital" in answer.text and "tax rate" in answer.text
    assert answer.grounding.passed and answer.grounding.attempts == 1
    assert first.model == suite.MODEL and first.build_id == "20261211T091610Z"
    assert 0 < (first.cost_usd or 0) < 0.10


def test_a_second_reply_resends_the_first_as_the_api_returned_it(
    frozen_session: suite.Session,
) -> None:
    items = held(frozen_session, "roic")
    turns = list(dict.fromkeys(i.turn_id for i in items))
    assert len(turns) == 2
    assert [i.kind.value for i in items if i.turn_id == turns[1]] == [
        "user",
        "tool_call",
        "tool_result",
        "answer",
    ]
    second = answer_of(items)
    printed = figures(items)
    # Five fiscal years of the metric, each as printed, and ids that go on from the first reply.
    assert "61.6%" in second.text and "2025-11-28" in second.text
    assert all(c in printed for c in second.cites)
    first_reply_ids = {f for i in items if i.turn_id == turns[0] for f in figures([i])}
    assert not first_reply_ids & {
        f for i in items if i.turn_id == turns[1] and i.tool_result for f in figures([i])
    }
    # The second reply's requests replayed, so its history was byte for byte what was recorded:
    # the first reply's rounds went back exactly as the API returned them.
    assert second.grounding.passed


def test_a_trade_question_gets_evidence_the_room_card_and_no_verdict(
    frozen_session: suite.Session,
) -> None:
    answer = answer_of(held(frozen_session, "buy"))
    room = next(a for a in answer.actions if a.kind == "open_room")
    assert room.href == "/fund/room?ticker=ADBE" and room.ticker == "ADBE" and room.costs
    assert answer.grounding.passed and answer.grounding.attempts == 1
    rules = grounding.GroundingRules(
        surface=loop.LlmSurface.RESEARCH,
        verdict_phrases=tuple(replay_config(Path()).verdict_phrases),
    )
    for phrase in rules.verdict_phrases:
        assert phrase not in answer.text.lower(), phrase
    assert len(answer.cites) >= 5 and answer.unknowns and answer.questions


def test_a_null_metric_is_reported_with_its_reason_never_a_number(
    frozen_session: suite.Session,
) -> None:
    items = held(frozen_session, "missing")
    answer = answer_of(items)
    null = next(
        f
        for i in items
        if i.tool_result
        for f in i.tool_result.figures
        if f.metric_id == "greenblatt_roc"
    )
    assert null.value is None and null.text == "n/m" and null.note is not None
    assert "not meaningful" in answer.text and "zero or negative" in answer.text
    # No figure is given for it: the only percentages in the answer are other metrics' own.
    first = answer.text.split("\n\n")[0]
    assert not grounding.figures(first)


def test_the_screen_chat_runs_the_preset_on_fictional_companies(
    synthetic_session: suite.Session,
) -> None:
    items = held(synthetic_session, "screen")
    answer = answer_of(items)
    assert "fictional" in answer.text
    ran = [i.tool_result for i in items if i.tool_result and i.tool_result.tool == "run_screen"]
    assert ran[0].ok and ran[0].view is not None and ran[0].view["preset"] == "quality-compounders"
    # The model asked for the same screen again; it was not run twice.
    assert [r.ok for r in ran] == [True, False]
    card = next(a for a in answer.actions if a.kind == "open_screener")
    assert card.href == "/screener?preset=quality-compounders"
    assert "no data to test" in answer.text


def test_the_adobe_chat_cites_figures_and_the_filing_s_own_words(
    frozen_session: suite.Session,
) -> None:
    items = held(frozen_session, "margin")
    answer = answer_of(items)
    steps = [i.tool_call.tool for i in items if i.tool_call]
    assert steps == ["find_company", "company_snapshot", "filing_text", "comps"]
    excerpts = {e.id for i in items if i.tool_result for e in i.tool_result.excerpts}
    assert excerpts & set(answer.cites) and set(figures(items)) & set(answer.cites)
    # Ids the model left in its prose are citations, not prose.
    assert "[e" not in answer.text and "[f" not in answer.text
    assert "89.3%" in answer.text and answer.choices


def test_glint_nebula_ask_prints_the_steps_and_the_answer_with_its_sources(
    frozen_session: suite.Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(nebula_cli, "open_chat", lambda: frozen_session.chat)
    result = runner.invoke(
        app,
        [
            "nebula",
            "ask",
            suite.BY_KEY["roic"].questions[0],
            "--model",
            suite.MODEL,
            "--effort",
            "medium",
        ],
    )
    assert result.exit_code == 0, result.output
    out = result.output
    assert "· Looking up “Adobe”…" in out and "· Tracing ADBE’s roic to its inputs…" in out
    assert "the formula and 13 inputs" in out
    assert "59.4%" in out and "average invested capital" in out
    assert "accession 0000796343-26-000156" in out  # under Sources
    assert "Sonnet 5.5 · medium · $0.0" in out and "build 20261211T091610Z" in out
    assert "What I don’t know:" in out and "chat " in out.splitlines()[-1]


def test_glint_nebula_chats_lists_them(
    frozen_session: suite.Session, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    frozen_session.run("missing")
    monkeypatch.setenv("GLINT_DB_DIR", str(frozen_session.world.user_db.path.parent))

    def same_database(_path: Path) -> UserDatabase:
        return frozen_session.world.user_db

    monkeypatch.setattr(nebula_cli, "UserDatabase", same_database)
    result = runner.invoke(app, ["nebula", "chats"])
    assert result.exit_code == 0, result.output
    assert "What is Adobe's return on capital by Greenblatt's formula?" in result.output
