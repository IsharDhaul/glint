"""The reply loop on the synthetic world, with a scripted model: what is stored at each step,
what is sent back to the model, and every way a reply ends without an answer.

The tools are the real ones; only the model's rounds are scripted. No test reaches a network."""

import json
from contextlib import closing
from pathlib import Path
from typing import Any

import pytest

from glint.contracts.enums import ChatEffort, ChatItemKind, ChatPlainReason, ChatStatus
from glint.contracts.nebula import ChatToolCall, ChatUserMessage
from glint.contracts.user import ConversationItemRow
from glint.llm.prompts import Prompt, load_prompt
from glint.llm.transport import BlockResponse, Usage
from glint.nebula import loop, store, tools
from glint.nebula.loop import Chat, history, reply, send, start
from glint.nebula.store import ConversationBusyError, Conversations
from glint.nebula.world import World
from tests.nebula.conftest import SONNET, answers, calls, chat_over, context
from tests.nebula.test_tools import suite_ticker

Q = "What is this company's operating margin?"


def items(chat: Chat, conversation_id: str) -> list[ConversationItemRow]:
    with closing(chat.user_db.connect()) as con:
        return Conversations(con, chat.owner_id).items(conversation_id)


def status(chat: Chat, conversation_id: str) -> ChatStatus:
    with closing(chat.user_db.connect()) as con:
        return Conversations(con, chat.owner_id).get(conversation_id).status


def ask(chat: Chat, text: str = Q, conversation_id: str | None = None, **pick: Any) -> str:
    """Send a message and run its reply; returns the chat's id."""
    if conversation_id is None:
        row, turn = start(chat, text, **pick)
    else:
        row, turn = send(chat, conversation_id, text, **pick)
    reply(chat, row.id, turn)
    return row.id


def unmarked(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Messages as sent, without the gateway's cache breakpoint."""
    out = json.loads(json.dumps(messages))
    for m in out:
        for block in m["content"]:
            block.pop("cache_control", None)
    return out


@pytest.fixture
def snapshot_call(synthetic: World) -> tuple[dict[str, Any], str, str]:
    """(a company_snapshot input, a figure it prints, that figure's id) on the synthetic world."""
    raw = {"ticker": suite_ticker(synthetic), "categories": ["profitability"]}
    out = tools.run_tool(context(synthetic), "company_snapshot", raw)
    figure = next(f for f in out.figures if f.metric_id == "operating_margin")
    return raw, figure.text, figure.id


def test_a_reply_stores_each_step_then_the_grounded_answer(
    synthetic: World, tmp_path: Path, snapshot_call: tuple[dict[str, Any], str, str]
) -> None:
    raw, margin, fid = snapshot_call
    prices = {"ticker": raw["ticker"]}
    script = [
        calls(("tu_1", "company_snapshot", raw), ("tu_2", "prices", prices)),
        answers(f"Its operating margin is {margin}, on a trailing basis.", cites=[fid]),
    ]
    chat, model = chat_over(synthetic, tmp_path, script)
    assert model is not None
    cid = ask(chat)
    rows = items(chat, cid)
    kinds = [r.kind.value for r in rows]
    assert kinds == ["user", "tool_call", "tool_call", "tool_result", "tool_result", "answer"]
    assert [r.seq for r in rows] == [1, 2, 3, 4, 5, 6] and len({r.turn_id for r in rows}) == 1
    shown = [store.item(r) for r in rows]
    call = shown[1].tool_call
    assert call is not None and call.label == f"Reading {raw['ticker']}’s metrics"
    result = shown[3].tool_result
    assert result is not None and result.ok and result.call_id == "tu_1"
    assert fid in {f.id for f in result.figures}
    # Ids go on across the round's calls: the second tool starts after the first one's last.
    second = shown[4].tool_result
    assert second is not None and second.figures[0].id == f"f{len(result.figures) + 1}"
    answer = shown[5].answer
    assert answer is not None and margin in answer.text and answer.cites == [fid]
    assert answer.grounding.passed and answer.grounding.attempts == 1
    assert shown[5].model == SONNET and shown[5].effort is ChatEffort.MEDIUM
    assert shown[5].build_id == "synthetic" and (shown[5].cost_usd or 0) > 0
    assert status(chat, cid) is ChatStatus.IDLE

    # What the model was sent: its own turn back exactly as it came, then both results together.
    first, second_request = model.sent
    assert [m["role"] for m in first["messages"]] == ["user"]
    context_text, question = (b["text"] for b in first["messages"][0]["content"])
    assert context_text.startswith("<context>\nBuild synthetic.") and question == Q
    assert "Synthetic build" in context_text and "A paper fund exists" in context_text
    sent = unmarked(second_request["messages"])
    assert [m["role"] for m in sent] == ["user", "assistant", "user"]
    assert sent[1]["content"] == script[0].blocks
    # Both results together, then where the reply stands: seven of its eight rounds are left.
    assert [b.get("tool_use_id") for b in sent[2]["content"]] == ["tu_1", "tu_2", None]
    assert sent[2]["content"][2]["text"].startswith("Rounds left in this reply: seven.")
    assert second_request["system"] == first["system"] and second_request["tools"] == first["tools"]
    # The stored items give that conversation back, with the answer's own turn after it.
    assert history(rows) == [*sent, {"role": "assistant", "content": script[1].blocks}]


def test_a_planted_figure_is_retried_once_then_withheld_with_the_results_kept(
    synthetic: World, tmp_path: Path, snapshot_call: tuple[dict[str, Any], str, str]
) -> None:
    raw, _, _ = snapshot_call
    invented = answers("Its operating margin is 99.9%, the best in its sector.")
    chat, model = chat_over(
        synthetic, tmp_path, [calls(("tu_1", "company_snapshot", raw)), invented, invented]
    )
    assert model is not None
    cid = ask(chat)
    rows = items(chat, cid)
    assert [r.kind.value for r in rows] == ["user", "tool_call", "tool_result", "plain"]
    plain = store.item(rows[-1]).plain
    assert plain is not None and plain.reason is ChatPlainReason.GROUNDING_FAILED
    assert plain.grounding is not None and not plain.grounding.passed
    assert plain.grounding.attempts == 2 and plain.grounding.fallback
    assert any("invented number 99.9%" in r for r in plain.grounding.reasons)
    assert rows[-1].api_json is None  # the model's withheld words are not part of the chat
    # The retry carried the reasons, after the answer it rejected.
    assert len(model.sent) == 3
    retry = model.sent[2]["messages"]
    assert [m["role"] for m in retry][-2:] == ["assistant", "user"]
    assert "invented number 99.9%" in retry[-1]["content"][0]["text"]
    # The tool's result is still there, and the chat goes on from it.
    kept = store.item(rows[2]).tool_result
    assert kept is not None and kept.figures
    model.rounds.append(answers("It has no figure I can show for that."))
    ask(chat, "And in words?", cid)
    later = items(chat, cid)
    assert later[-1].kind is ChatItemKind.ANSWER
    resent = model.sent[3]["messages"]
    assert "99.9%" not in json.dumps(resent)
    assert [m["role"] for m in resent] == ["user", "assistant", "user"]
    # The kept result and the countdown that followed it, then the new message: a line saying a
    # new reply starts (that countdown is no longer true), the context, the words.
    assert [b["type"] for b in resent[2]["content"]] == ["tool_result", *["text"] * 4]
    assert resent[2]["content"][2]["text"] == loop.NEW_REPLY


def test_a_retry_that_passes_is_the_answer_and_keeps_what_the_model_saw(
    synthetic: World, tmp_path: Path, snapshot_call: tuple[dict[str, Any], str, str]
) -> None:
    raw, margin, fid = snapshot_call
    bad = answers("Its operating margin is 99.9%.")
    good = answers(f"Its operating margin is {margin}.", cites=[fid])
    chat, model = chat_over(
        synthetic, tmp_path, [calls(("tu_1", "company_snapshot", raw)), bad, good]
    )
    assert model is not None
    cid = ask(chat)
    rows = items(chat, cid)
    answer = store.item(rows[-1]).answer
    assert answer is not None and answer.grounding.passed and answer.grounding.attempts == 2
    assert any("99.9%" in r for r in answer.grounding.reasons) and "99.9" not in answer.text
    api = rows[-1].api_json
    assert api is not None and [m["role"] for m in api["before"]] == ["assistant", "user"]
    # The next reply resends the rejected turn and its correction, in order, before the answer.
    model.rounds.append(answers("Nothing to add."))
    ask(chat, "Anything else?", cid)
    roles = [m["role"] for m in model.sent[3]["messages"]]
    assert roles == ["user", "assistant", "user", "assistant", "user", "assistant", "user"]


@pytest.mark.parametrize(
    ("text", "fields", "why"),
    [
        ("The stock looks cheap and is undervalued here.", {}, 'verdict phrase "undervalued"'),
        ("It is a steady business.", {"cites": ["f999"]}, "cites ids no tool printed"),
        ("It rivals ZZZZQ in its sector.", {}, "unknown ticker ZZZZQ"),
        ("  ", {}, "the answer has no text"),
    ],
)
def test_what_the_check_refuses(
    synthetic: World, tmp_path: Path, text: str, fields: dict[str, Any], why: str
) -> None:
    refused = answers(text, **fields)
    chat, _ = chat_over(synthetic, tmp_path, [refused, refused])
    rows = items(chat, ask(chat))
    plain = store.item(rows[-1]).plain
    assert plain is not None and plain.reason is ChatPlainReason.GROUNDING_FAILED
    assert plain.grounding is not None and any(why in r for r in plain.grounding.reasons)


def test_an_answer_that_is_not_the_json_asked_for_is_refused(
    synthetic: World, tmp_path: Path
) -> None:
    prose = BlockResponse(
        model=SONNET,
        blocks=[{"type": "text", "text": "Here is my answer in prose."}],
        stop_reason="end_turn",
        usage=Usage(input_tokens=900, output_tokens=50),
    )
    chat, _ = chat_over(synthetic, tmp_path, [prose, prose])
    plain = store.item(items(chat, ask(chat))[-1]).plain
    assert plain is not None and plain.grounding is not None
    assert "not the JSON format" in plain.grounding.reasons[0]


def test_a_trade_question_gets_the_room_card_built_by_code(
    synthetic: World, tmp_path: Path, snapshot_call: tuple[dict[str, Any], str, str]
) -> None:
    raw, margin, fid = snapshot_call
    ticker = raw["ticker"]
    screen = {"preset": "quality-compounders", "screen": ""}
    final = answers(
        f"That is a decision for the fund's process. The evidence: its margin is {margin}.",
        cites=[fid],
        actions=[
            {"kind": "open_room", "ticker": ticker.lower()},
            {"kind": "open_research", "ticker": ticker},
            {"kind": "generate_report", "ticker": ticker},
            {"kind": "open_screener", "ticker": None},
            {"kind": "open_filing", "ticker": None},  # nothing to open: dropped
            {"kind": "open_room", "ticker": ticker},  # the same card twice: once
        ],
    )
    chat, _ = chat_over(
        synthetic,
        tmp_path,
        [calls(("tu_1", "company_snapshot", raw), ("tu_2", "run_screen", screen)), final],
    )
    answer = store.item(items(chat, ask(chat, "Should I buy it?"))[-1]).answer
    assert answer is not None
    cards = {a.kind: a for a in answer.actions}
    assert list(cards) == ["open_room", "open_research", "generate_report", "open_screener"]
    assert cards["open_room"].href == f"/fund/room?ticker={ticker}" and cards["open_room"].costs
    assert cards["open_research"].href == f"/research/{ticker}"
    assert not cards["open_research"].costs and cards["generate_report"].costs
    assert cards["open_screener"].href == "/screener?preset=quality-compounders"
    assert "Quality compounders" in cards["open_screener"].label


def test_no_key_is_a_plain_view_that_costs_nothing_and_the_chat_goes_on(
    synthetic: World, tmp_path: Path
) -> None:
    chat, _ = chat_over(synthetic, tmp_path, None)
    cid = ask(chat)
    rows = items(chat, cid)
    assert [r.kind.value for r in rows] == ["user", "plain"]
    shown = store.item(rows[-1])
    assert shown.plain is not None and shown.plain.reason is ChatPlainReason.NO_API_KEY
    assert shown.cost_usd == 0 and shown.model == SONNET and status(chat, cid) is ChatStatus.IDLE
    ask(chat, "Still there?", cid)
    assert [r.kind.value for r in items(chat, cid)] == ["user", "plain", "user", "plain"]


def test_a_reply_that_reaches_the_run_cap_stops_with_what_it_read(
    synthetic: World, tmp_path: Path, snapshot_call: tuple[dict[str, Any], str, str]
) -> None:
    raw, _, _ = snapshot_call
    costly = calls(("tu_1", "company_snapshot", raw))
    costly = BlockResponse(
        model=SONNET,
        blocks=costly.blocks,
        stop_reason="tool_use",
        usage=Usage(input_tokens=60_000, output_tokens=8_000),  # $0.20 on Sonnet 5.5
    )
    chat, model = chat_over(synthetic, tmp_path, [costly], run_budget_usd=0.30)
    assert model is not None
    cid = ask(chat)
    rows = items(chat, cid)
    assert [r.kind.value for r in rows] == ["user", "tool_call", "tool_result", "plain"]
    shown = store.item(rows[-1])
    assert shown.plain is not None and shown.plain.reason is ChatPlainReason.RUN_BUDGET
    assert shown.cost_usd == pytest.approx(0.20) and len(model.sent) == 1
    # One reply is one run (C12): the next message has the whole cap again.
    model.rounds.append(answers("Its figures are above."))
    ask(chat, "Go on.", cid)
    assert items(chat, cid)[-1].kind is ChatItemKind.ANSWER


def test_a_first_round_the_cap_refuses_means_the_chat_is_too_long(
    synthetic: World, tmp_path: Path
) -> None:
    chat, model = chat_over(synthetic, tmp_path, [], run_budget_usd=0.01)
    assert model is not None
    plain = store.item(items(chat, ask(chat))[-1]).plain
    assert plain is not None and plain.reason is ChatPlainReason.TOO_LONG and model.sent == []


def test_a_reply_stops_at_the_round_limit(
    synthetic: World, tmp_path: Path, snapshot_call: tuple[dict[str, Any], str, str]
) -> None:
    raw, _, _ = snapshot_call
    chat, model = chat_over(
        synthetic,
        tmp_path,
        [calls(("tu_1", "company_snapshot", raw)), calls(("tu_2", "build_meta", {}))],
        max_tool_rounds=2,
    )
    assert model is not None
    rows = items(chat, ask(chat))
    # The last round's call is not run: no round is left to read it.
    assert [r.kind.value for r in rows] == ["user", "tool_call", "tool_result", "plain"]
    plain = store.item(rows[-1]).plain
    assert plain is not None and plain.reason is ChatPlainReason.TOOL_ROUNDS
    assert len(model.sent) == 2


def test_a_chat_past_the_history_limit_asks_for_a_new_one_without_a_model_call(
    synthetic: World, tmp_path: Path
) -> None:
    chat, model = chat_over(
        synthetic, tmp_path, [answers("It is a company.")], max_history_tokens=1000
    )
    assert model is not None
    cid = ask(chat)  # 1,200 tokens in and 300 out: past the limit from here on
    ask(chat, "And then?", cid)
    plain = store.item(items(chat, cid)[-1]).plain
    assert plain is not None and plain.reason is ChatPlainReason.TOO_LONG and len(model.sent) == 1


def test_a_refusal_is_a_plain_view(synthetic: World, tmp_path: Path) -> None:
    refused = BlockResponse(
        model=SONNET, blocks=[], stop_reason="refusal", usage=Usage(900, 10), refusal_category=None
    )
    chat, _ = chat_over(synthetic, tmp_path, [refused])
    plain = store.item(items(chat, ask(chat))[-1]).plain
    assert plain is not None and plain.reason is ChatPlainReason.REFUSAL


def test_one_reply_at_a_time_and_an_interrupted_one_is_ended(
    synthetic: World, tmp_path: Path
) -> None:
    chat, model = chat_over(synthetic, tmp_path, [answers("It is a company.")])
    assert model is not None
    row, _ = start(chat, Q)
    with pytest.raises(ConversationBusyError):
        send(chat, row.id, "Too soon")
    assert [r.kind.value for r in items(chat, row.id)] == ["user"]
    # The process that was answering is gone (a restart): the chat is still marked working.
    loop._LIVE.clear()  # pyright: ignore[reportPrivateUsage]
    _, second = send(chat, row.id, "After the restart")
    reply(chat, row.id, second)
    rows = items(chat, row.id)
    assert [r.kind.value for r in rows] == ["user", "plain", "user", "answer"]
    assert (
        rows[1].turn_id == rows[0].turn_id and rows[1].payload_json["message"] == loop.INTERRUPTED
    )
    assert status(chat, row.id) is ChatStatus.IDLE


def test_a_message_is_checked_as_the_api_checks_it(synthetic: World, tmp_path: Path) -> None:
    chat, _ = chat_over(synthetic, tmp_path, [])
    for text, model, where in [
        ("   ", None, "text"),
        ("x" * 8001, None, "text"),
        ("q", "gpt-9", "model"),
    ]:
        with pytest.raises(loop.ChatError) as caught:
            start(chat, text, model)
        assert caught.value.where == where
    with closing(chat.user_db.connect()) as con:
        assert Conversations(con, chat.owner_id).all() == []


def test_the_choice_of_model_and_effort_is_kept_for_the_next_reply(
    synthetic: World, tmp_path: Path
) -> None:
    chat, model = chat_over(synthetic, tmp_path, [answers("One."), answers("Two.")])
    assert model is not None
    cid = ask(chat, model="claude-opus-5-5", effort=ChatEffort.HIGH)
    ask(chat, "Again", cid)
    assert [r["model"] for r in model.sent] == ["claude-opus-5-5"] * 2
    assert [r["output_config"]["effort"] for r in model.sent] == ["high", "high"]
    rows = items(chat, cid)
    assert rows[-1].model == "claude-opus-5-5" and rows[-1].effort is ChatEffort.HIGH


def test_a_repeated_call_is_not_run_again_and_the_model_is_told_to_answer(
    synthetic: World, tmp_path: Path, snapshot_call: tuple[dict[str, Any], str, str]
) -> None:
    raw, margin, fid = snapshot_call
    chat, model = chat_over(
        synthetic,
        tmp_path,
        [
            calls(("tu_1", "company_snapshot", raw)),
            calls(("tu_2", "company_snapshot", raw)),
            answers(f"Its operating margin is {margin}.", cites=[fid]),
        ],
    )
    assert model is not None
    rows = items(chat, ask(chat))
    first, again = (store.item(r).tool_result for r in rows if r.kind is ChatItemKind.TOOL_RESULT)
    assert first is not None and first.ok and first.figures
    assert again is not None and not again.ok and again.figures == []
    assert again.error is not None and again.error.startswith("Already read in this reply")
    told = model.sent[2]["messages"][-1]["content"][0]
    assert told["is_error"] and "write the answer now" in told["content"]
    assert rows[-1].kind is ChatItemKind.ANSWER
    # The same call in a later reply is run: a new build may have landed between replies.
    model.rounds = [calls(("tu_3", "company_snapshot", raw)), answers("Read again.")]
    ask(chat, "Once more", rows[0].conversation_id)
    later = store.item(items(chat, rows[0].conversation_id)[-2]).tool_result
    assert later is not None and later.ok and later.figures


def test_the_model_is_told_how_many_rounds_are_left_in_words() -> None:
    assert loop.rounds_left(7) == (
        "Rounds left in this reply: seven. Answer as soon as the question is covered."
    )
    assert "Answer now unless one more call is essential" in loop.rounds_left(3)
    assert "Your next message must be the answer's JSON" in loop.rounds_left(1)
    for left in range(1, 20):
        assert not any(ch.isdigit() for ch in loop.rounds_left(left))  # never a quotable figure


def test_the_notes_are_the_model_s_own_and_only_what_is_shown_is_checked(
    synthetic: World, tmp_path: Path, snapshot_call: tuple[dict[str, Any], str, str]
) -> None:
    raw, margin, fid = snapshot_call
    final = answers(
        f"Its operating margin is {margin}.",
        cites=[fid],
        notes="Margin printed. I guess about 99.9% of peers are worse; maybe undervalued.",
    )
    chat, _ = chat_over(synthetic, tmp_path, [calls(("tu_1", "company_snapshot", raw)), final])
    rows = items(chat, ask(chat))
    answer = store.item(rows[-1]).answer
    assert answer is not None and answer.grounding.passed and answer.grounding.attempts == 1
    # The notes are never stored where the page reads them.
    assert "99.9" not in json.dumps(rows[-1].payload_json)
    # A countdown is the loop's own words: it is not something a figure can be traced to.
    assert not any("Rounds left" in part for part in loop.source_text(rows))


def test_a_retry_that_calls_a_tool_keeps_the_rejected_turn_where_it_happened(
    synthetic: World, tmp_path: Path, snapshot_call: tuple[dict[str, Any], str, str]
) -> None:
    raw, margin, fid = snapshot_call
    bad = answers("Its operating margin is 99.9%.")
    script = [
        calls(("tu_1", "company_snapshot", raw)),
        bad,
        calls(("tu_2", "prices", {"ticker": raw["ticker"]})),  # the retry reads more first
        answers(f"Its operating margin is {margin}.", cites=[fid]),
        answers("Nothing to add."),
    ]
    chat, model = chat_over(synthetic, tmp_path, script)
    assert model is not None
    cid = ask(chat)
    rows = items(chat, cid)
    assert [r.kind.value for r in rows] == [
        "user",
        "tool_call",
        "tool_result",
        "tool_call",
        "tool_result",
        "answer",
    ]
    # The rejected turn and its correction ride on the first item stored after them.
    second_call, final = rows[3].api_json, rows[5].api_json
    assert second_call is not None and final is not None
    assert [m["role"] for m in second_call["before"]] == ["assistant", "user"]
    assert "before" not in final
    answer = store.item(rows[5]).answer
    assert answer is not None and answer.grounding.attempts == 2
    # So the next reply resends the conversation in the order it happened.
    ask(chat, "Anything else?", cid)
    resent = unmarked(model.sent[4]["messages"])
    assert [m["role"] for m in resent] == [*["user", "assistant"] * 4, "user"]
    assert resent[3]["content"] == bad.blocks
    assert "invented number 99.9%" in resent[4]["content"][0]["text"]
    assert resent[5]["content"] == script[2].blocks
    assert resent[:-2] == unmarked(model.sent[3]["messages"])
    assert resent[-2] == {"role": "assistant", "content": script[3].blocks}


def test_a_retry_that_calls_a_tool_and_fails_again_still_replays_in_order(
    synthetic: World, tmp_path: Path, snapshot_call: tuple[dict[str, Any], str, str]
) -> None:
    raw, _, _ = snapshot_call
    bad = answers("Its operating margin is 99.9%.")
    chat, model = chat_over(
        synthetic,
        tmp_path,
        [bad, calls(("tu_1", "company_snapshot", raw)), bad, answers("In words only.")],
    )
    assert model is not None
    cid = ask(chat)
    assert [r.kind.value for r in items(chat, cid)] == ["user", "tool_call", "tool_result", "plain"]
    ask(chat, "Then in words?", cid)
    resent = model.sent[3]["messages"]
    assert [m["role"] for m in resent] == ["user", "assistant", "user", "assistant", "user"]
    assert resent[3]["content"][-1]["type"] == "tool_use"


def test_ids_never_repeat_after_a_tool_that_failed_part_way(
    synthetic: World,
    tmp_path: Path,
    snapshot_call: tuple[dict[str, Any], str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    raw, _, _ = snapshot_call
    real = tools.TOOLS["prices"]

    def breaks(ctx: tools.ToolContext, i: Any) -> tools.ToolOutput:
        real.run(ctx, i)  # prints its figures, taking their ids…
        raise RuntimeError("…and then fails")

    monkeypatch.setitem(
        tools.TOOLS,
        "prices",
        tools.Tool("prices", real.description, real.input, breaks, real.label),
    )
    chat, model = chat_over(
        synthetic,
        tmp_path,
        [
            calls(("tu_1", "company_snapshot", raw)),
            calls(("tu_2", "prices", {"ticker": raw["ticker"]})),
            calls(("tu_3", "valuation", {"ticker": raw["ticker"]})),
            answers("Read."),
            calls(("tu_4", "mandate", {})),
            answers("Read again."),
        ],
    )
    assert model is not None
    cid = ask(chat)
    ask(chat, "And the mandate?", cid)
    results = [r.payload_json for r in items(chat, cid) if r.kind is ChatItemKind.TOOL_RESULT]
    assert [p["ok"] for p in results] == [True, False, True, True]
    ids = [f["id"] for p in results for f in p["figures"]]
    assert len(ids) == len(set(ids))
    numbers = [int(i[1:]) for i in ids]
    assert numbers == sorted(numbers) and numbers[-1] > len(ids)  # a gap, and no id twice


def test_a_message_whose_reply_cannot_start_is_ended_not_left_working(
    synthetic: World, tmp_path: Path
) -> None:
    chat, model = chat_over(synthetic, tmp_path, [answers("Here now.")])
    assert model is not None
    row, turn = start(chat, Q)
    loop.abandon(chat, row.id, turn)
    rows = items(chat, row.id)
    assert [r.kind.value for r in rows] == ["user", "plain"]
    assert status(chat, row.id) is ChatStatus.IDLE
    ask(chat, "Again", row.id)
    assert items(chat, row.id)[-1].kind is ChatItemKind.ANSWER


def test_replies_a_stopped_process_left_working_are_ended(synthetic: World, tmp_path: Path) -> None:
    chat, _ = chat_over(synthetic, tmp_path, [])
    stuck, _ = start(chat, Q)
    live, _ = start(chat, "Still being answered")
    loop._LIVE.discard(loop._key(chat, stuck.id))  # pyright: ignore[reportPrivateUsage]
    assert loop.recover_interrupted(chat.user_db) == 1
    rows = items(chat, stuck.id)
    assert [r.kind.value for r in rows] == ["user", "plain"]
    assert rows[1].payload_json["message"] == loop.INTERRUPTED
    assert status(chat, stuck.id) is ChatStatus.IDLE
    assert status(chat, live.id) is ChatStatus.WORKING  # this process is still answering it
    assert loop.recover_interrupted(chat.user_db) == 0
    loop._LIVE.clear()  # pyright: ignore[reportPrivateUsage]


def test_a_chat_started_under_another_brief_is_sent_without_its_thinking(
    synthetic: World, tmp_path: Path, snapshot_call: tuple[dict[str, Any], str, str]
) -> None:
    raw, _, _ = snapshot_call
    chat, model = chat_over(
        synthetic,
        tmp_path,
        [calls(("tu_1", "company_snapshot", raw)), answers("Read."), answers("Same brief.")],
    )
    assert model is not None
    cid = ask(chat)
    ask(chat, "Again", cid)

    def thinking(request: dict[str, Any]) -> int:
        return sum(b["type"] == "thinking" for m in request["messages"] for b in m["content"])

    assert thinking(model.sent[2]) == 1  # the same brief: its turn goes back as it came
    # The brief, a tool or the answer's schema changed since: the version in llm_calls differs.
    chat.prompt = Prompt(chat.prompt.name, "2+rules.2+tools.changed", chat.prompt.system)
    model.rounds.append(answers("Another brief."))
    ask(chat, "And now", cid)
    assert thinking(model.sent[3]) == 0
    assert [b["type"] for b in model.sent[3]["messages"][1]["content"]] == ["tool_use"]
    assert items(chat, cid)[-1].kind is ChatItemKind.ANSWER


def test_the_brief_s_version_covers_the_tools_and_the_answer_s_schema(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    version = loop.chat_prompt().version
    assert version.startswith("1+rules.") and "+tools." in version
    real = tools.TOOLS["build_meta"]
    monkeypatch.setitem(
        tools.TOOLS,
        "build_meta",
        tools.Tool("build_meta", real.description + " Reworded.", real.input, real.run, real.label),
    )
    assert loop.chat_prompt().version != version
    assert loop.chat_prompt().system == load_prompt(loop.PROMPT_PATH).system


def test_a_tool_input_with_a_verdict_word_is_not_run_or_shown(
    synthetic: World, tmp_path: Path
) -> None:
    screen = {
        "dsl_version": 1,
        "name": "Undervalued compounders",
        "filters": {"op": "and", "children": [{"metric": "roic", "cmp": "gte", "value": 0.1}]},
    }
    chat, model = chat_over(
        synthetic,
        tmp_path,
        [
            calls(("tu_1", "run_screen", {"preset": "", "screen": json.dumps(screen)})),
            answers("I ran no screen."),
        ],
    )
    assert model is not None
    rows = items(chat, ask(chat, "Find me some bargains"))
    call, result = store.item(rows[1]).tool_call, store.item(rows[2]).tool_result
    assert call is not None and call.input == {} and call.label == loop.REFUSED_LABEL
    assert result is not None and not result.ok and result.error == loop.REFUSED_ERROR
    assert result.figures == [] and result.view is None
    # The model is told which phrase; the page is shown none of it.
    assert "undervalued" in model.sent[1]["messages"][-1]["content"][0]["content"]
    shown = json.dumps([r.payload_json for r in rows[1:]]).lower()
    assert "undervalued" not in shown and "compounders" not in shown


def test_history_answers_a_call_left_without_its_result(synthetic: World) -> None:
    with closing(synthetic.user_db.connect()) as con:
        chats = Conversations(con, synthetic.user_db.ensure().id)
        c = chats.create("Cut off", SONNET, ChatEffort.MEDIUM)
        chats.append(
            c.id, "t1", ChatUserMessage(text="q"), api=loop.user_message("<context/>", "q")
        )
        use: dict[str, Any] = {"type": "tool_use", "id": "tu_9", "name": "build_meta", "input": {}}
        call = ChatToolCall(call_id="tu_9", tool="build_meta", label="Reading", input={})
        chats.append(c.id, "t1", call, api={"role": "assistant", "content": [use]})
        chats.append(c.id, "t2", ChatUserMessage(text="q2"), api=loop.user_message("<c/>", "q2"))
        messages = history(chats.items(c.id))
    assert [m["role"] for m in messages] == ["user", "assistant", "user"]
    first = messages[2]["content"][0]
    assert first["type"] == "tool_result" and first["tool_use_id"] == "tu_9" and first["is_error"]
    assert [b["type"] for b in messages[2]["content"]] == ["tool_result", "text", "text"]


def test_ids_go_on_from_what_the_chat_already_printed(
    synthetic: World, tmp_path: Path, snapshot_call: tuple[dict[str, Any], str, str]
) -> None:
    raw, _, _ = snapshot_call
    chat, model = chat_over(
        synthetic,
        tmp_path,
        [calls(("tu_1", "company_snapshot", raw)), answers("Read."), answers("Read again.")],
    )
    assert model is not None
    cid = ask(chat)
    printed = len(items(chat, cid)[2].payload_json["figures"])
    model.rounds.insert(0, calls(("tu_2", "company_snapshot", raw)))
    ask(chat, "Once more", cid)
    again = [r for r in items(chat, cid) if r.kind is ChatItemKind.TOOL_RESULT][-1]
    assert again.payload_json["figures"][0]["id"] == f"f{printed + 1}"
