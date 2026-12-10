"""The room contract's decision fields (WT-64), holding reviews (WT-66), a debate's order and
build, and a pitch section's note: additive, and optional for rows stored before."""

from datetime import UTC, date, datetime

import pytest
from pydantic import ValidationError

from glint.contracts.enums import (
    DebateKind,
    DebateStatus,
    HoldReason,
    KillCriterionKind,
    LedgerEventType,
    NoActionReason,
    PitchNoteCode,
    ProposalAction,
    ReviewTriggerKind,
    TradeAction,
)
from glint.contracts.pitch import PitchNote, PitchSection
from glint.contracts.room import (
    AgentTurn,
    Debate,
    DebateOrder,
    DebateSummary,
    KeyUnknown,
    KillCriterion,
    NoAction,
    ProposalRequest,
    ReviewTrigger,
)
from glint.llm.client import PlainReason

OLD_TURN = {
    "order": 1,
    "agent": "analyst",
    "model": "claude-sonnet-5-5",
    "prompt_version": "2+rules.2",
    "output": {"action": "buy", "size": 0.05, "conviction": 0.55},
    "grounded": True,
    "withheld": False,
    "created_at": datetime(2026, 12, 7, 22, 15, tzinfo=UTC),
}


def test_a_turn_stored_before_the_fields_still_validates_and_reads_null() -> None:
    turn = AgentTurn.model_validate(OLD_TURN)
    assert turn.p_thesis is None and turn.upside is None and turn.downside is None
    assert turn.kill_criteria is None and turn.key_unknowns is None and turn.no_action is None
    sent = turn.model_dump(mode="json")
    for name in ("p_thesis", "upside", "downside", "kill_criteria", "key_unknowns", "no_action"):
        assert sent[name] is None  # the API always sends the key


def test_a_turn_carries_the_decision_fields() -> None:
    turn = AgentTurn.model_validate(
        {
            **OLD_TURN,
            "p_thesis": 0.62,
            "upside": 0.35,
            "downside": -0.2,
            "kill_criteria": [
                {"kind": "exit_trigger", "trigger": "stop_loss:-0.2"},
                {"kind": "filing_condition", "condition": "Free cash flow turns negative."},
            ],
            "key_unknowns": [
                {"question": "Does the margin hold?", "resolved_by": "The next annual report"}
            ],
        }
    )
    assert turn.kill_criteria == [
        KillCriterion(kind=KillCriterionKind.EXIT_TRIGGER, trigger="stop_loss:-0.2"),
        KillCriterion(
            kind=KillCriterionKind.FILING_CONDITION, condition="Free cash flow turns negative."
        ),
    ]
    assert turn.key_unknowns == [
        KeyUnknown(question="Does the margin hold?", resolved_by="The next annual report")
    ]


@pytest.mark.parametrize("p", [-0.01, 1.01])
def test_p_thesis_is_a_probability(p: float) -> None:
    with pytest.raises(ValidationError):
        AgentTurn.model_validate({**OLD_TURN, "p_thesis": p})


def test_no_action_says_who_decided_it() -> None:
    forced = NoAction(reason=NoActionReason.LOW_PROBABILITY, forced=True, min_p_thesis=0.55)
    assert forced.explanation is None
    chosen = NoAction.model_validate(
        {"reason": "MISSING_DATA", "forced": False, "explanation": "No cash flow figures."}
    )
    assert chosen.reason is NoActionReason.MISSING_DATA and chosen.min_p_thesis is None
    with pytest.raises(ValidationError):
        NoAction.model_validate({"reason": "NOT_A_REASON", "forced": False})


def test_the_new_values_are_additions() -> None:
    assert DebateStatus.NO_ACTION.value == "no_action"
    assert LedgerEventType.NO_ACTION.value == "no_action"
    assert [r.value for r in NoActionReason] == [
        "MISSING_DATA", "STALE_DATA", "CONFLICTING_FILINGS", "LOW_PROBABILITY", "NO_NEW_EVIDENCE",
    ]  # fmt: skip
    # Everything that was there before is still there, unchanged.
    assert {s.value for s in DebateStatus} >= {
        "running", "awaiting_decision", "decided", "blocked", "withheld",
    }  # fmt: skip


# --- Holding reviews (WT-66): additive, and a debate stored before them is a proposal -----------

OLD_PROPOSAL = {
    "id": "p1",
    "fund_id": "f1",
    "ticker": "ADBE",
    "cik": "0000796343",
    "action": "buy",
    "direction": "long",
    "size": 0.0,
    "report_id": "r1",
    "pitch_id": None,
    "created_at": datetime(2026, 12, 7, 22, 15, tzinfo=UTC),
}
OLD_SUMMARY = {
    "id": "p1",
    "ticker": "ADBE",
    "status": "decided",
    "created_at": datetime(2026, 12, 7, 22, 15, tzinfo=UTC),
}
OLD_DEBATE = {**OLD_SUMMARY, "proposal": OLD_PROPOSAL, "turns": [OLD_TURN], "checks": []}


def test_a_debate_stored_before_reviews_is_a_proposal_with_no_triggers() -> None:
    debate = Debate.model_validate({**OLD_DEBATE, "decision": None})
    assert debate.kind is DebateKind.PROPOSAL and debate.triggers == []
    assert debate.proposal.action is ProposalAction.BUY  # a stored "buy" reads as it did
    assert debate.turns[0].cited_evidence is None
    sent = debate.model_dump(mode="json")
    assert sent["kind"] == "proposal" and sent["triggers"] == []  # the API always sends both
    assert DebateSummary.model_validate(OLD_SUMMARY).kind is DebateKind.PROPOSAL


def test_a_review_carries_why_it_was_due_and_the_evidence_it_cites() -> None:
    debate = Debate.model_validate(
        {
            **OLD_DEBATE,
            "decision": None,
            "kind": "review",
            "status": "no_action",
            "proposal": {**OLD_PROPOSAL, "action": "hold", "size": 0.051},
            "turns": [{**OLD_TURN, "cited_evidence": ["filing:0000796343-26-000123"]}],
            "triggers": [
                {"kind": "scheduled", "detail": "Last reviewed 2026-12-08, 7 days ago."},
                {"kind": "new_evidence", "detail": "1 evidence item since 2026-12-08."},
            ],
        }
    )
    assert debate.kind is DebateKind.REVIEW
    assert debate.proposal.action is ProposalAction.HOLD
    assert debate.triggers == [
        ReviewTrigger(
            kind=ReviewTriggerKind.SCHEDULED, detail="Last reviewed 2026-12-08, 7 days ago."
        ),
        ReviewTrigger(
            kind=ReviewTriggerKind.NEW_EVIDENCE, detail="1 evidence item since 2026-12-08."
        ),
    ]
    assert debate.turns[0].cited_evidence == ["filing:0000796343-26-000123"]
    with pytest.raises(ValidationError):
        ReviewTrigger.model_validate({"kind": "a_hunch", "detail": "It felt due."})


def test_hold_opens_a_review_and_is_never_a_request() -> None:
    # A proposal row holds every trade a request can ask for, and `hold` besides.
    assert [a.value for a in ProposalAction] == [*(a.value for a in TradeAction), "hold"]
    assert ProposalRequest(ticker="ADBE").action is TradeAction.BUY
    with pytest.raises(ValidationError):
        ProposalRequest.model_validate({"ticker": "ADBE", "action": "hold"})


def test_a_hold_has_a_no_action_reason_or_its_own() -> None:
    forced = NoAction(
        reason=NoActionReason.NO_NEW_EVIDENCE,
        forced=True,
        explanation="Code turned this trade into a hold: it cites nothing new.",
    )
    assert forced.min_p_thesis is None  # no probability threshold was involved
    chosen = NoAction.model_validate(
        {"reason": "THESIS_INTACT", "forced": False, "explanation": "Unchanged."}
    )
    assert chosen.reason is HoldReason.THESIS_INTACT
    # A reason both could read stays a no-action reason, as it was stored before WT-66.
    again = NoAction.model_validate({"reason": "NO_NEW_EVIDENCE", "forced": True})
    assert again.reason is NoActionReason.NO_NEW_EVIDENCE
    with pytest.raises(ValidationError):
        NoAction.model_validate({"reason": "NOT_A_REASON", "forced": False})


def test_the_review_values_are_additions() -> None:
    assert LedgerEventType.REVIEW.value == "review"
    assert list(LedgerEventType)[-2:] == [LedgerEventType.NO_ACTION, LedgerEventType.REVIEW]
    assert [k.value for k in DebateKind] == ["proposal", "review"]
    assert [k.value for k in ReviewTriggerKind] == [
        "scheduled", "new_evidence", "price_move", "exit_trigger_near", "brake_near",
    ]  # fmt: skip
    # The two enums in the agents' answer format are untouched: a value added to either would
    # change every request, and with it every recording.
    assert [a.value for a in TradeAction] == ["buy", "add", "trim", "sell"]
    assert [r.value for r in HoldReason] == ["THESIS_INTACT"]
    assert not {r.value for r in HoldReason} & {r.value for r in NoActionReason}


# --- The order and the build (CONTRACT after WT-54): additive, null on a debate stored before --


def test_a_debate_stored_before_the_order_and_build_reads_them_null() -> None:
    old = Debate.model_validate({**OLD_DEBATE, "decision": None})
    assert old.order is None and old.report_build_id is None
    sent = old.model_dump(mode="json")
    assert sent["order"] is None and sent["report_build_id"] is None  # the API sends both keys


def test_a_decided_debate_names_its_order_and_fill_session_and_its_reports_build() -> None:
    debate = Debate.model_validate(
        {
            **OLD_DEBATE,
            "decision": None,
            "order": {"id": "o1", "fill_session": "2026-12-08"},
            "report_build_id": "20261205T221429Z",
        }
    )
    assert debate.order == DebateOrder(id="o1", fill_session=date(2026, 12, 8))
    assert debate.report_build_id == "20261205T221429Z"
    with pytest.raises(ValidationError):  # a session is a date, never free text
        DebateOrder.model_validate({"id": "o1", "fill_session": "next close"})


# --- PitchSection.note (WT-54's follow-up): additive, null on a pitch stored before ------------


OLD_SECTION = {"key": "thesis", "title": "Thesis", "text": None, "claim_ids": ["c1"]}


def test_a_pitch_section_stored_before_the_note_reads_null() -> None:
    old = PitchSection.model_validate(OLD_SECTION)
    assert old.note is None and old.model_dump(mode="json")["note"] is None


def test_a_section_without_words_says_why() -> None:
    s = PitchSection.model_validate(
        {**OLD_SECTION, "note": {"code": "grounding_failed", "message": "Failed twice."}}
    )
    assert s.note == PitchNote(code=PitchNoteCode.GROUNDING_FAILED, message="Failed twice.")
    with pytest.raises(ValidationError):
        PitchNote.model_validate({"code": "a_hunch", "message": "It felt wrong."})


def test_the_note_codes_cover_every_plain_view_reason() -> None:
    """The gateway's reasons reach the pitch unchanged: a new one must be added here too."""
    assert {r.value for r in PlainReason} <= {c.value for c in PitchNoteCode}
