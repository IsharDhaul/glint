"""Holding reviews on the awkward cases (WT-66): a sale that meets a share split at the broker
(decisions/WT-26.md), a position decided before the fund recorded a probability or kill criteria
(the first real holding is one), and the scorecard reading a hold as the room does."""

import dataclasses
from contextlib import closing
from datetime import date

import pytest

from glint.agents import inputs as ins
from glint.agents import store
from glint.agents.debate import decide, review_thresholds, start_review
from glint.agents.roles import AnalystAnswer
from glint.agents.runner import review_run
from glint.contracts.enums import (
    AgentRole,
    DebateStatus,
    DecisionOutcome,
    LedgerEventType,
    OrderSide,
    ReviewTriggerKind,
)
from glint.contracts.room import ReviewTrigger
from glint.fund import book as books
from glint.fund import store as funds
from glint.fund.prices import PriceBook, Series, Split
from glint.research.store import get_digest
from glint.scorecard import read as scorecard_read
from tests.agents.conftest import (
    Held,
    claim,
    filing_item,
    hold_answer,
    pm_answer,
    risk_answer,
    say_review,
    sent_inputs,
    trade_answer,
)


def first_week(h: Held, after: int = 0) -> int:
    start = h.decided if after == 0 else h.session(after)
    n = after
    while (h.session(n) - start).days < 7:
        n += 1
    return n


def shares(h: Held) -> float:
    with closing(h.room.connect()) as con:
        fund = funds.get(con, h.room.owner_id, h.s.fund_id)
        book = books.book_at(
            con, h.room.owner_id, h.s.fund_id, fund.starting_capital, h.s.clock.session()
        )
    return book.quantity(h.s.ticker)


# --- A sale and a split ----------------------------------------------------------------------------


def reverse_split(h: Held, on: date, ratio: int) -> None:
    """A 1-for-`ratio` reverse split of the suite company at `on`'s open, on a near-flat tape:
    the close is `ratio` times higher from that session, so the holding's value doesn't move."""
    prices = h.room.prices
    s = prices.series(h.s.ticker)
    fill = prices.close(h.s.ticker, h.filled)
    assert fill is not None
    closes: list[float] = []
    for n, (day, close) in enumerate(zip(s.dates, s.closes, strict=True)):
        if day <= h.filled:
            closes.append(close)
        else:
            wobble = 1.001 if n % 2 else 0.999
            closes.append(fill * wobble * (ratio if day >= on else 1))
    changed = Series(
        dates=s.dates, closes=tuple(closes), volumes=s.volumes, splits=(Split(on, ratio, 1),)
    )
    h.room.prices = PriceBook(
        build_id=prices.build_id,
        benchmark=prices.benchmark,
        calendar=prices.calendar,
        loader=lambda t: changed if t == h.s.ticker else prices.series(t),
        companies=prices.company,
    )


def approve_sale(h: Held, action: str, size: float, accession: str) -> None:
    """A review that proposes a sale on a new filing, taken through to an approved order."""
    day = h.s.clock.session()
    h.evidence.planted.append(filing_item(accession, day))
    cited = h.evidence.planted[-1].id
    say_review(
        h.s.transport,
        "trade",
        trade_answer(h.s.ticker, claim(h.s), action, size, cited_evidence=[cited]),
    )
    h.s.transport.say(AgentRole.RISK, risk_answer(size))
    h.s.transport.say(AgentRole.PM, pm_answer("approve", size))
    [rec] = review_run(h.room).debates
    assert rec.status is DebateStatus.AWAITING_DECISION
    decide(h.room, rec.proposal.id, DecisionOutcome.APPROVE)


def test_a_reviews_sale_goes_through_the_brokers_split_rule(held: Held) -> None:
    """A review's order is an order like any other: the broker's own rule on fractions after a
    split applies to it (decisions/WT-26.md), with nothing in the review path to get round it."""
    h = held
    n = first_week(h)
    before = shares(h)
    assert before == int(before) and before > 2000  # whole shares, as bought
    reverse_split(h, h.session(n + 1), 5000)  # at the open of the session the sale would fill

    # 1. A trim to half, approved the session before the split. On the new basis the sale is
    #    less than one share: it is refused with a reason, never written as a zero fill.
    h.go(n)
    approve_sale(h, "trim", 0.03, "0000000001-25-000042")
    order = h.events(LedgerEventType.ORDER)[-1]
    assert order.payload["side"] == OrderSide.SELL.value and order.payload["quantity"] > 1000
    fills = len(h.events(LedgerEventType.FILL))
    h.go(n + 1)
    rejected = h.events(LedgerEventType.ORDER_REJECTED)
    assert len(rejected) == 1 and rejected[0].payload["ticker"] == h.s.ticker
    assert "share" in str(rejected[0].payload["reason"])
    assert len(h.events(LedgerEventType.FILL)) == fills  # nothing filled
    after = shares(h)
    assert after == pytest.approx(before / 5000) and 0 < after < 1  # the fraction is still held
    assert h.weight() == pytest.approx(0.06, abs=0.005)  # and is worth what it was

    # 2. A week on, a sale of the whole position: it sells exactly the fraction held.
    h.s.transport.sent.clear()
    m = first_week(h, n)
    h.go(m)
    approve_sale(h, "sell", 0.0, "0000000001-25-000043")
    order = h.events(LedgerEventType.ORDER)[-1]
    assert order.payload["quantity"] == pytest.approx(after)
    h.go(m + 1)
    assert len(h.events(LedgerEventType.ORDER_REJECTED)) == 1
    assert h.events(LedgerEventType.FILL)[-1].payload["quantity"] == pytest.approx(after)
    assert shares(h) == 0 and h.weight() == 0
    # Sold out: nothing is left to review.
    assert review_run(h.room, dry_run=True).due == []


# --- A position decided before the decision fields --------------------------------------------------


def test_a_position_decided_before_the_fields_is_reviewed_without_them(held: Held) -> None:
    """The fund's first real holding was decided under the prompt before WT-64: its analyst gave
    no probability, no ranges, no kill criteria and no key unknowns. A review says so ("—", with
    the reason), asks for no criteria check, and still measures the exit triggers."""
    h = held
    day = h.go(first_week(h))
    with closing(h.room.connect()) as con:
        fund = funds.get(con, h.room.owner_id, h.s.fund_id)
        pos = ins.position(con, h.room.owner_id, fund, h.s.ticker, day)
        digest = get_digest(con, h.room.owner_id, h.s.report_id)
    assert pos is not None and digest is not None and pos.basis.analyst is not None
    old_fields = ("whats_new", "valuation", "case_against", "p_thesis", "upside", "downside",
                  "kill_criteria", "key_unknowns")  # fmt: skip
    old = AnalystAnswer.model_validate(
        {k: v for k, v in pos.basis.analyst.model_dump(mode="json").items() if k not in old_fields}
    )
    assert old.p_thesis is None and old.kill_criteria is None
    before = dataclasses.replace(pos, decisions=(dataclasses.replace(pos.basis, analyst=old),))
    trigger = ReviewTrigger(kind=ReviewTriggerKind.SCHEDULED, detail="Planted: the week is up.")
    ctx = ins.review_context(
        h.room.prices, before, day, triggers=[trigger], digest=digest, found=ins.Evidence(),
        th=review_thresholds(h.room.config),
    )  # fmt: skip
    assert ctx.criteria == () and ctx.to_check == ()

    say_review(h.s.transport, "hold", hold_answer(h.s.ticker, criteria=[]))
    rec = start_review(h.room, ctx)
    assert rec.status is DebateStatus.NO_ACTION
    shown = sent_inputs(h.s.transport.sent[0])["review"]["last_decision"]
    assert shown["probability_ranges_kill_criteria_and_key_unknowns"] == (
        "— (this decision was made before the fund recorded them)"
    )
    assert "p_thesis" not in shown and "kill_criteria" not in shown
    assert shown["action"] == "buy" and shown["decided_by"] == "a person"
    # The decision's stored exit trigger is still measured by code.
    [stop] = shown["exit_triggers"]
    assert stop["trigger"] == "a stop-loss at −15.0% since the fill"
    assert stop["status"] == "has not fired" and stop["distance"].endswith("of return from firing")


# --- The scorecard ---------------------------------------------------------------------------------


def test_the_scorecard_reads_a_hold_as_the_room_does(held: Held) -> None:
    """WT-63's scorecard derives each debate's status from the same rows as the room. A hold is
    the same mark as no action, so the two agree without a change to the scorecard."""
    h = held
    h.go(first_week(h))
    say_review(h.s.transport, "hold", hold_answer(h.s.ticker))
    [rec] = review_run(h.room).debates
    with closing(h.room.connect()) as con:
        rows = scorecard_read.debates(con, h.room.owner_id, h.s.fund_id)
        mine = [store.read(con, h.room.owner_id, r.proposal_id).status.value for r in rows]
    # The scorecard names a decided debate by its outcome; the review's row is the room's status.
    assert [r.status for r in rows] == ["approved", "no_action"] and mine[1] == "no_action"
    assert rows[1].proposal_id == rec.proposal.id and rows[1].p_thesis == 0.6
    assert not rows[1].decided and rows[1].decision_id is None
