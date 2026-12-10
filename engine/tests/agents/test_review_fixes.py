"""What the WT-66 review (README §8.8) found, each pinned by a test:

- a stop-loss a review already held through let later trades past the no-new-evidence rule;
- a filing listed while its text couldn't be read, or was past the cap, was never shown again;
- a review's trade decision read as "hold" in the history later prompts carry;
- a second debate could open on a name whose trade awaited a decision or a fill, and a name
  `glint fund run` had debated could be reviewed the same session;
- a withheld review was tried again every session;
- a review's revision turn had no instructions, and could flip an add into a sale;
- the limit check's bound was named from the checker's answer, not the trade's direction.
"""

from contextlib import closing
from pathlib import Path

import pytest

from glint.agents import inputs as ins
from glint.agents import review_suite as rs
from glint.agents.debate import decide, start_and_run, terms
from glint.agents.runner import review_run
from glint.contracts.enums import (
    AgentRole,
    DebateStatus,
    DecisionOutcome,
    LedgerEventType,
    LimitStage,
    NoActionReason,
    ReviewTriggerKind,
    TradeAction,
)
from glint.contracts.room import LimitCheck, ProposalRequest
from glint.fund import store as funds
from tests.agents.conftest import (
    Held,
    analyst_answer,
    claim,
    filing_item,
    flat_from,
    hold_answer,
    no_action_answer,
    pm_answer,
    risk_answer,
    say_review,
    sent_inputs,
    text_item,
    trade_answer,
    with_closes,
)
from tests.agents.test_review_cases import approve_sale
from tests.agents.test_review_due import plan, quiet_tape

K = ReviewTriggerKind
ACCESSION = "0000000001-25-000042"
LATER = "0000000001-25-000043"


def week_after(h: Held, after: int | None = None) -> int:
    """Sessions after the fill at which seven calendar days have passed since the decision, or
    since the session `after`."""
    start = h.decided if after is None else h.session(after)
    n = 0 if after is None else after
    while (h.session(n) - start).days < 7:
        n += 1
    return n


def new_evidence(h: Held) -> dict[str, object]:
    return sent_inputs(h.s.transport.sent[-1])["review"]["new_since_last_look"]


def position(h: Held) -> ins.Position | None:
    with closing(h.room.connect()) as con:
        fund = funds.get(con, h.room.owner_id, h.s.fund_id)
        return ins.position(con, h.room.owner_id, fund, h.s.ticker, h.s.clock.session())


# --- N4: a fired trigger is news once ----------------------------------------------------------------


def test_a_stop_loss_a_review_held_through_does_not_let_a_later_sale_past(held: Held) -> None:
    h = held
    fill = h.room.prices.close(h.s.ticker, h.filled)
    assert fill is not None
    h.room.prices = with_closes(
        h.room.prices, h.s.ticker, flat_from(h.room.prices, h.s.ticker, h.session(1), fill * 0.8)
    )
    h.go(2)
    # The stop-loss at −15% has fired. The review sees it, and holds.
    say_review(h.s.transport, "hold", hold_answer(h.s.ticker))
    [one] = review_run(h.room).debates
    assert K.EXIT_TRIGGER_NEAR in {t.kind for t in one.triggers}

    # A week on, nothing is new. A sale that cites nothing is a hold: the fired trigger was
    # news to the last review, not to this one.
    h.s.transport.sent.clear()
    h.go(week_after(h, 2))
    say_review(h.s.transport, "trade", trade_answer(h.s.ticker, claim(h.s), "sell", 0.0))
    [two] = review_run(h.room).debates
    assert [t.kind for t in two.triggers] == [K.SCHEDULED]
    turn = two.turns[0].turn
    assert two.status is DebateStatus.NO_ACTION and turn.no_action is not None
    assert turn.no_action.forced and turn.no_action.reason is NoActionReason.NO_NEW_EVIDENCE
    assert "has fired since then" in (turn.no_action.explanation or "")
    assert h.events(LedgerEventType.REVIEW)[-1].payload["new_basis"] == {}
    # The review is still told, as a fact, that the trigger fired.
    shown = sent_inputs(h.s.transport.sent[0])["review"]["last_decision"]["exit_triggers"]
    assert shown[0]["status"].startswith("fired at the ")


# --- Evidence a review couldn't be shown comes back ---------------------------------------------------


def test_a_filing_whose_text_could_not_be_read_is_read_at_the_next_review(held: Held) -> None:
    h = held
    quiet_tape(h, {})
    first = week_after(h)
    day = h.go(first)
    # The 8-K is listed, but its exhibits couldn't be fetched this time.
    h.evidence.planted = [filing_item(ACCESSION, day)]
    h.evidence.incomplete = frozenset({ACCESSION})
    say_review(h.s.transport, "hold", hold_answer(h.s.ticker))
    review_run(h.room)
    filing = f"filing:{ACCESSION}"
    payload = h.events(LedgerEventType.REVIEW)[-1].payload
    assert payload["evidence_shown"] == [filing] and payload["evidence_incomplete"] == [filing]

    # The next session its text can be read. The filing doesn't make the holding due again...
    quote = "We now expect revenue growth of about ten percent."
    h.evidence.planted.append(text_item(ACCESSION, day, quote))
    h.evidence.incomplete = frozenset()
    h.go(first + 1)
    assert plan(h).due == []
    # ...and the next review, a week on, reads the text it missed, and only that.
    h.s.transport.sent.clear()
    second = week_after(h, first)
    h.go(second)
    cited = h.evidence.planted[1].id
    say_review(
        h.s.transport,
        "hold",
        hold_answer(h.s.ticker, reason="THESIS_INTACT", cited_evidence=[cited]),
    )
    [two] = review_run(h.room).debates
    assert [t.kind for t in two.triggers] == [K.SCHEDULED]
    assert [i["id"] for i in new_evidence(h)["evidence"]] == [cited]  # type: ignore[index]
    payload = h.events(LedgerEventType.REVIEW)[-1].payload
    assert payload["evidence_incomplete"] == [] and payload["evidence_items"] == [cited]

    # Read in full: the review after that is shown nothing.
    h.s.transport.sent.clear()
    h.go(week_after(h, second))
    say_review(h.s.transport, "hold", hold_answer(h.s.ticker))
    review_run(h.room)
    assert new_evidence(h)["evidence"] == []


def test_text_the_cap_leaves_out_is_shown_at_the_next_review(held: Held) -> None:
    h = held
    quiet_tape(h, {})
    cfg = h.room.config
    two = cfg.reviews.model_copy(update={"max_evidence_items": 2})
    h.room.config = cfg.model_copy(update={"reviews": two})
    first = week_after(h)
    day = h.go(first)
    a, b, c = (text_item(ACCESSION, day, f"Sentence {n}.", start=100 * n) for n in (1, 2, 3))
    h.evidence.planted = [filing_item(ACCESSION, day), a, b, c]
    say_review(h.s.transport, "hold", hold_answer(h.s.ticker, reason="THESIS_INTACT"))
    review_run(h.room)
    new = new_evidence(h)
    assert [i["id"] for i in new["evidence"]] == [f"filing:{ACCESSION}", a.id]  # type: ignore[index]
    assert new["evidence_not_shown"] == (
        "text from 1 of these filings is past this review's cap; the next review reads it"
    )
    assert h.events(LedgerEventType.REVIEW)[-1].payload["evidence_incomplete"] == [
        f"filing:{ACCESSION}"
    ]

    h.s.transport.sent.clear()
    h.go(week_after(h, first))
    say_review(h.s.transport, "hold", hold_answer(h.s.ticker, reason="THESIS_INTACT"))
    review_run(h.room)
    new = new_evidence(h)
    assert [i["id"] for i in new["evidence"]] == [b.id, c.id]  # type: ignore[index]
    assert "evidence_not_shown" not in new
    assert h.events(LedgerEventType.REVIEW)[-1].payload["evidence_incomplete"] == []


def test_the_real_evidence_source_says_which_filings_it_could_not_read(
    tmp_path: Path, held: Held
) -> None:
    """`runner.SecEvidence` over WT-65's committed fixtures, with no model to find the outlook
    sentences: both releases are listed, flagged as not fully read, and only that is noted."""
    w = rs.load_world()
    source = rs.offline_evidence(tmp_path / "raw", w.prices(), None)
    found = source.items("ADBE", rs.CASES["fired"].decided, run_id=None)
    assert found.incomplete == {"0000796343-26-000144", "0000796343-26-000147"}
    assert len(found.notes) == 2 and all(
        "outlook sentences weren't found" in n for n in found.notes
    )
    assert not [n for n in found.notes if "exhibit list" in n]  # how it was found isn't a note
    listed = source.filings("ADBE", rs.CASES["fired"].decided)
    assert [f.id for f in listed][:2] == [
        "filing:0000796343-26-000144",
        "filing:0000796343-26-000147",
    ]
    assert held.s.ticker != "ADBE"  # the fixture fund is synthetic; this source is real filings


# --- One debate a name ------------------------------------------------------------------------------------


def test_a_review_s_trade_blocks_another_until_it_is_decided_and_filled(held: Held) -> None:
    h = held
    quiet_tape(h, {})
    n = week_after(h)
    day = h.go(n)
    h.evidence.planted = [filing_item(ACCESSION, day)]
    cited = h.evidence.planted[0].id
    say_review(
        h.s.transport,
        "trade",
        trade_answer(h.s.ticker, claim(h.s), "trim", 0.03, cited_evidence=[cited]),
    )
    h.s.transport.say(AgentRole.RISK, risk_answer(0.03))
    h.s.transport.say(AgentRole.PM, pm_answer("approve", 0.03))
    [rec] = review_run(h.room).debates
    assert rec.status is DebateStatus.AWAITING_DECISION

    # The next session another filing arrives. The first trade still waits for a decision.
    h.go(n + 1)
    h.evidence.planted.append(filing_item(LATER, h.session(n + 1)))
    waiting = plan(h)
    assert waiting.due == [] and waiting.quiet == []
    assert waiting.skipped == [
        (h.s.ticker, f"a trade on it awaits your decision (debate {rec.proposal.id})")
    ]
    # Approved: now its order waits to fill.
    decide(h.room, rec.proposal.id, DecisionOutcome.APPROVE)
    assert plan(h).skipped == [(h.s.ticker, "an order in it is waiting to fill")]
    # Filled: the holding is reviewable again, and the second filing is still unread.
    h.go(n + 2)
    after = plan(h)
    assert [d.ticker for d in after.due] == [h.s.ticker]
    assert K.NEW_EVIDENCE in {t.kind for t in after.due[0].triggers}

    # History names the trade that was decided, not the "hold" a review opens at.
    with closing(h.room.connect()) as con:
        hist = ins.history(con, h.room.owner_id, h.s.fund_id, h.s.cik)
    assert [(e["action"], e["outcome"]) for e in hist] == [
        ("buy", "approve"),
        ("review", "trim proposed"),
        ("trim", "approve"),
    ]
    assert hist[2]["size"] == "3.0%"


def test_a_name_fund_run_debated_this_session_is_not_also_reviewed(held: Held) -> None:
    h = held
    quiet_tape(h, {})
    h.go(week_after(h))
    h.s.transport.say_no_action(no_action_answer(h.s.ticker, [claim(h.s)]))
    start_and_run(h.room, ProposalRequest(ticker=h.s.ticker, action=TradeAction.ADD))
    h.s.transport.sent.clear()
    run = review_run(h.room)
    assert run.debates == [] and run.due == []
    assert run.skipped == [(h.s.ticker, "already debated this session")]
    assert h.s.transport.sent == []


# --- A withheld review ------------------------------------------------------------------------------------


def test_a_withheld_review_is_tried_again_when_the_next_is_due_not_every_session(
    held: Held,
) -> None:
    h = held
    quiet_tape(h, {})
    n = week_after(h)
    day = h.go(n)
    h.evidence.planted = [filing_item(ACCESSION, day), text_item(ACCESSION, day, "A sentence.")]
    bad = hold_answer(h.s.ticker, criteria=[])  # the filing criterion unchecked: rejected twice
    say_review(h.s.transport, "hold", bad)
    say_review(h.s.transport, "hold", bad)
    [rec] = review_run(h.room).debates
    assert rec.status is DebateStatus.WITHHELD and h.events(LedgerEventType.REVIEW) == []

    # The next session: not due. The filing it listed doesn't bring it back every day.
    h.go(n + 1)
    quiet = plan(h)
    assert quiet.due == []
    [d] = quiet.quiet
    assert d.last_look == day and "was withheld" in d.notes[0]
    pos = position(h)
    assert pos is not None and pos.last_look.failed and not pos.last_answered.review

    # A week after the failed try it is due again, and reads the filing it never read.
    h.s.transport.sent.clear()
    h.go(week_after(h, n))
    say_review(h.s.transport, "hold", hold_answer(h.s.ticker, reason="THESIS_INTACT"))
    [again] = review_run(h.room).debates
    assert [t.kind for t in again.triggers] == [K.SCHEDULED]
    assert again.status is DebateStatus.NO_ACTION
    assert len(new_evidence(h)["evidence"]) == 2  # type: ignore[arg-type]
    assert sent_inputs(h.s.transport.sent[0])["review"]["last_look"]["what"] == (
        "the decision that last traded the position"
    )


# --- The revision turn --------------------------------------------------------------------------------------


def revised_review(h: Held, *revisions: dict[str, object]) -> tuple[str, str]:
    """A review whose trim to 2% the risk manager only half accepts (4%), so the analyst
    revises. Returns the evidence id cited and the claim key."""
    quiet_tape(h, {})
    day = h.go(week_after(h))
    h.evidence.planted = [filing_item(ACCESSION, day), text_item(ACCESSION, day, "A sentence.")]
    cited, c = h.evidence.planted[1].id, claim(h.s)
    say_review(
        h.s.transport, "trade", trade_answer(h.s.ticker, c, "trim", 0.02, cited_evidence=[cited])
    )
    h.s.transport.say(AgentRole.RISK, risk_answer(0.04))
    for answer in revisions:
        say_review(h.s.transport, "trade", answer)
    return cited, c


def test_a_review_s_revision_goes_on_to_the_pm_with_its_own_check(held: Held) -> None:
    h = held
    cited, c = revised_review(h)
    say_review(
        h.s.transport, "trade", trade_answer(h.s.ticker, c, "trim", 0.04, cited_evidence=[cited])
    )
    h.s.transport.say(AgentRole.PM, pm_answer("approve", 0.04))
    [rec] = review_run(h.room).debates
    assert rec.status is DebateStatus.AWAITING_DECISION
    assert h.s.transport.roles_sent() == [
        AgentRole.ANALYST, AgentRole.RISK, AgentRole.ANALYST, AgentRole.PM,
    ]  # fmt: skip
    assert [x.check.stage for x in rec.checks] == [LimitStage.PROPOSAL, LimitStage.REVISION]
    assert terms(rec).checked == pytest.approx(0.04)
    # The revision is told what it is, in its inputs: the review prompt has no section for it.
    revision = sent_inputs(h.s.transport.sent[2])["revision"]
    assert revision["what_to_do"].startswith("The risk manager has answered your first proposal")
    assert "smallest_size_every_limit_allows" in revision["limit_check"]
    assert revision["risk"]["largest_size_accepted"] == "4.0%"
    # One REVIEW event, for the first answer; the revision is part of the debate.
    assert len(h.events(LedgerEventType.REVIEW)) == 1
    assert h.events(LedgerEventType.NO_ACTION) == []


def test_a_revision_cannot_change_sides_and_is_held_to_the_evidence_rule(held: Held) -> None:
    h = held
    cited, c = revised_review(h)
    # First a revision that turns the trim into an add: sent back, as any broken rule is.
    say_review(
        h.s.transport, "trade", trade_answer(h.s.ticker, c, "add", 0.08, cited_evidence=[cited])
    )
    # Then a smaller trim that cites nothing: code makes it a hold.
    say_review(h.s.transport, "trade", trade_answer(h.s.ticker, c, "trim", 0.04))
    [rec] = review_run(h.room).debates
    assert h.s.transport.roles_sent() == [
        AgentRole.ANALYST, AgentRole.RISK, AgentRole.ANALYST, AgentRole.ANALYST,
    ]  # fmt: skip
    assert rec.status is DebateStatus.NO_ACTION and len(rec.turns) == 3
    last = rec.turns[-1].turn
    assert last.output is not None and last.output["action"] == "trim"  # the add was never stored
    assert last.no_action is not None and last.no_action.forced
    assert last.no_action.reason is NoActionReason.NO_NEW_EVIDENCE
    # The first answer has its REVIEW event (a trim, not held); the revision's hold is a
    # NO_ACTION event, as a revision's is in any debate. No PM, no order.
    [review] = h.events(LedgerEventType.REVIEW)
    assert review.payload["answer"] == "trim" and review.payload["hold"] is False
    [stopped] = h.events(LedgerEventType.NO_ACTION)
    assert stopped.payload["reason"] == "NO_NEW_EVIDENCE" and stopped.payload["forced"] is True
    assert len(h.events(LedgerEventType.ORDER)) == 1  # the buy that opened the position


# --- The position through its life ------------------------------------------------------------------------


def test_a_position_through_a_trim_a_sale_and_a_new_purchase(held: Held) -> None:
    h = held
    quiet_tape(h, {})
    n = week_after(h)
    h.go(n)
    approve_sale(h, "trim", 0.03, ACCESSION)
    h.go(n + 1)
    pos = position(h)
    assert pos is not None and pos.opened == h.decided and len(pos.decisions) == 2
    assert pos.basis.analyst is not None and pos.basis.analyst.action is TradeAction.TRIM
    assert pos.basis.fill_session == h.session(n + 1)
    # The buy's decision, the review that proposed the trim, the trim's decision.
    assert [look.review for look in pos.looks] == [False, True, False]
    assert pos.last_look.session == h.session(n) and f"filing:{ACCESSION}" in pos.seen_filings

    # Sold out: no position. Bought again: a new one, with none of the old one's looks.
    m = week_after(h, n)
    h.go(m)
    approve_sale(h, "sell", 0.0, LATER)
    h.go(m + 1)
    assert position(h) is None and plan(h).due == []
    c = claim(h.s)
    h.s.transport.say(AgentRole.ANALYST, analyst_answer(h.s.ticker, c, size=0.05))
    h.s.transport.say(AgentRole.RISK, risk_answer(0.05))
    h.s.transport.say(AgentRole.PM, pm_answer("approve", 0.05))
    rec = start_and_run(h.room, ProposalRequest(ticker=h.s.ticker))
    decide(h.room, rec.proposal.id, DecisionOutcome.APPROVE)
    h.go(m + 2)
    again = position(h)
    assert again is not None and again.opened == h.session(m + 1) and len(again.decisions) == 1
    assert [look.review for look in again.looks] == [False]
    assert again.basis.analyst is not None and again.basis.analyst.action is TradeAction.BUY


# --- The limit check's bound ---------------------------------------------------------------------------------


def test_the_limit_bound_is_named_for_the_trade_s_direction() -> None:
    check = LimitCheck(
        stage=LimitStage.PROPOSAL, mandate_version=1, results=[], passed=False, max_size=0.02
    )
    # An add on a holding already past a limit: the checker's answer is below the weight, and
    # it is still the largest size the add may reach.
    assert "largest_size_every_limit_allows" in ins.check_view(check, 0.05)
    assert "largest_size_every_limit_allows" in ins.check_view(check, 0.05, 0.08)
    # A trim or a sell: the furthest the holding may be cut.
    assert ins.check_view(check, 0.05, 0.0)["smallest_size_every_limit_allows"] == "2.0%"
