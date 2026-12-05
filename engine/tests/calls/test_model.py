"""The transcript model: fictional ids, structural checks, question-and-answer pairing."""

from datetime import date

import pytest

from glint.calls.model import (
    CallModelError,
    call_id,
    company_id,
    management_segments,
    parse_call_id,
    qa_pairs,
    quarter_key,
    validate_call,
)
from glint.contracts.calls import Call, Participant, Segment
from glint.contracts.enums import CallSection, ParticipantSide

P, Q = CallSection.PREPARED, CallSection.QA


def make_call(segments: list[tuple[CallSection, str, str]], **overrides: object) -> Call:
    fields: dict[str, object] = {
        "id": "fict-03-2026q3",
        "company_id": "fict-03",
        "company_name": "Tessaly Robotics",
        "quarter": "2026Q3",
        "call_date": date(2026, 10, 29),
        "participants": [
            Participant(name="Operator", role="Conference operator", side=ParticipantSide.OPERATOR),
            Participant(
                name="Ana", role="Chief Executive Officer", side=ParticipantSide.MANAGEMENT
            ),
            Participant(
                name="Ben", role="Chief Financial Officer", side=ParticipantSide.MANAGEMENT
            ),
            Participant(
                name="Cy", role="Analyst, Fictional Partners", side=ParticipantSide.ANALYST
            ),
            Participant(name="Di", role="Analyst, Fictional Capital", side=ParticipantSide.ANALYST),
        ],
        "segments": [
            Segment(order=i, section=sec, speaker=who, text=text)
            for i, (sec, who, text) in enumerate(segments)
        ],
    }
    fields.update(overrides)
    return Call.model_validate(fields)


GOOD = [
    (P, "Operator", "Welcome."),
    (P, "Ana", "Prepared remarks."),
    (Q, "Operator", "First question."),
    (Q, "Cy", "Question one?"),
    (Q, "Ana", "Answer one."),
    (Q, "Ben", "Follow-on detail."),
    (Q, "Di", "Question two?"),
    (Q, "Operator", "Next question."),  # Di's question goes unanswered
    (Q, "Cy", "Question three?"),
    (Q, "Ben", "Answer three."),
]


def test_ids_round_trip() -> None:
    assert company_id(3) == "fict-03"
    assert call_id("fict-03", "2026Q3") == "fict-03-2026q3"
    assert parse_call_id("fict-03-2026q3") == ("fict-03", "2026Q3")
    assert quarter_key("2026Q3") < quarter_key("2026Q4") < quarter_key("2027Q1")


@pytest.mark.parametrize(
    "bad", ["0000320193", "AAPL-2026q3", "fict-3-2026q3", "fict-03-2026Q3", "fict-03-2026q5", ""]
)
def test_non_fictional_call_ids_are_refused(bad: str) -> None:
    with pytest.raises(CallModelError):
        parse_call_id(bad)


@pytest.mark.parametrize("bad", ["AAPL", "0000320193", "fict-3"])
def test_non_fictional_company_ids_are_refused(bad: str) -> None:
    with pytest.raises(CallModelError):
        call_id(bad, "2026Q3")


def test_a_good_call_validates() -> None:
    call = make_call(GOOD)
    assert validate_call(call) is call
    assert call.fictional is True


@pytest.mark.parametrize(
    ("overrides", "match"),
    [
        ({"company_id": "AAPL", "id": "fict-03-2026q3"}, "must be fictional"),
        ({"id": "fict-04-2026q3"}, "disagrees"),
        ({"quarter": "2026Q2"}, "disagrees"),
    ],
)
def test_ids_must_agree_and_be_fictional(overrides: dict[str, object], match: str) -> None:
    with pytest.raises(CallModelError, match=match):
        validate_call(make_call(GOOD, **overrides))


def test_unknown_speaker_empty_text_and_order_gaps_are_refused() -> None:
    with pytest.raises(CallModelError, match="unknown"):
        validate_call(make_call([(P, "Nobody", "Hi.")]))
    with pytest.raises(CallModelError, match="empty"):
        validate_call(make_call([(P, "Ana", "  ")]))
    call = make_call(GOOD)
    gap = call.model_copy(update={"segments": call.segments[:1] + call.segments[2:]})
    with pytest.raises(CallModelError, match="orders"):
        validate_call(gap)


def test_prepared_remarks_cannot_follow_qa() -> None:
    with pytest.raises(CallModelError, match="after Q&A"):
        validate_call(make_call([(P, "Ana", "Hi."), (Q, "Cy", "Q?"), (P, "Ana", "More.")]))


def test_contract_refuses_cik_ticker_and_non_fictional_flag() -> None:
    call = make_call(GOOD).model_dump()
    for extra in ({"cik": "0000320193"}, {"ticker": "AAPL"}):
        with pytest.raises(ValueError):
            Call.model_validate({**call, **extra})
    with pytest.raises(ValueError):
        Call.model_validate({**call, "fictional": False})


def test_qa_pairs_take_the_next_management_turn() -> None:
    pairs = qa_pairs(make_call(GOOD))
    assert [(p.question.order, p.answer.order) for p in pairs] == [(3, 4), (8, 9)]


def test_management_segments_by_section() -> None:
    call = make_call(GOOD)
    assert [s.order for s in management_segments(call, P)] == [1]
    assert [s.order for s in management_segments(call, Q)] == [4, 5, 9]
    assert len(management_segments(call)) == 4
