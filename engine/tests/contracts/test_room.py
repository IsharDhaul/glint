"""The room contract's decision fields (WT-64): additive, and optional for rows stored before."""

from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from glint.contracts.enums import (
    DebateStatus,
    KillCriterionKind,
    LedgerEventType,
    NoActionReason,
)
from glint.contracts.room import AgentTurn, KeyUnknown, KillCriterion, NoAction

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
