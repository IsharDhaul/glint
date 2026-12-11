"""A holding's next review (`next_reviews`, `GET /api/fund/reviews/next`): judged exactly as a
dry run of `glint fund review` judges it, with a date only when code can give one."""

from contextlib import closing
from datetime import timedelta

import duckdb

from glint.agents.debate import decide
from glint.agents.runner import NextReviews, next_reviews, review_run
from glint.contracts.enums import (
    AgentRole,
    DebateStatus,
    DecisionOutcome,
    NextReviewNoteCode,
    NextReviewStatus,
    OrderSide,
    ReviewTriggerKind,
)
from glint.contracts.fund import OrderRequest
from glint.contracts.room import NextReview
from glint.fund.broker import PaperBroker
from tests.agents.conftest import (
    Held,
    claim,
    filing_item,
    hold_answer,
    pm_answer,
    risk_answer,
    say_review,
    trade_answer,
)
from tests.agents.test_review_due import first_week, hold_another, others, plan, quiet_tape

S = NextReviewStatus


def one(found: NextReviews | None, ticker: str) -> NextReview:
    assert found is not None
    [r] = [r for r in found.reviews if r.ticker == ticker]
    return r


def test_before_the_week_it_is_due_from_the_decision_plus_every_days(held: Held) -> None:
    h = held
    quiet_tape(h, {})
    h.go(first_week(h) - 1)
    r = one(next_reviews(h.room), h.s.ticker)
    every = h.room.config.reviews.every_days
    assert every is not None
    assert r.status is S.SCHEDULED and r.triggers == [] and r.note is None
    assert r.last_look == h.decided and r.reviewed is False and r.every_days == every
    assert r.due_from == h.decided + timedelta(days=every)
    assert plan(h).due == []  # the dry run agrees: nothing due yet


def test_due_now_names_what_fires_and_matches_the_dry_run(held: Held) -> None:
    h = held
    quiet_tape(h, {})
    day = h.go(first_week(h))
    found = next_reviews(h.room)
    assert found is not None and found.session == day
    r = one(found, h.s.ticker)
    assert r.status is S.DUE_NOW and r.due_from == day and not r.deferred
    [due] = plan(h).due
    assert r.triggers == list(due.triggers)
    assert [t.kind for t in r.triggers] == [ReviewTriggerKind.SCHEDULED]


def test_after_a_review_the_week_starts_again_from_it(held: Held) -> None:
    h = held
    quiet_tape(h, {})
    n = first_week(h)
    day = h.go(n)
    say_review(h.s.transport, "hold", hold_answer(h.s.ticker))
    review_run(h.room)
    h.go(n + 1)
    r = one(next_reviews(h.room), h.s.ticker)
    assert r.status is S.SCHEDULED and r.reviewed is True and r.last_look == day
    assert r.due_from == day + timedelta(days=r.every_days or 0)


def test_a_holding_past_the_session_cap_is_due_now_and_deferred(
    held: Held, cur: duckdb.DuckDBPyConnection
) -> None:
    h = held
    [(b, b_cik)] = others(cur, h.s.ticker, 1)
    hold_another(h, cur, b, b_cik)
    h.go(1)
    cfg = h.room.config
    h.room.config = cfg.model_copy(
        update={
            "reviews": cfg.reviews.model_copy(update={"max_per_session": 1, "move_sigma": 50.0})
        }
    )
    n = 1
    while (h.session(n) - h.session(0)).days < 7:
        n += 1
    h.go(n)
    found = next_reviews(h.room)
    run = plan(h)
    [ran] = run.due
    [waits] = run.deferred
    assert one(found, ran.ticker).deferred is False
    late = one(found, waits.ticker)
    assert late.status is S.DUE_NOW and late.deferred is True


def test_a_holding_with_no_decision_has_no_date_and_says_why(
    held: Held, cur: duckdb.DuckDBPyConnection
) -> None:
    h = held
    quiet_tape(h, {})
    [(other, _)] = others(cur, h.s.ticker, 1)
    with closing(h.room.connect()) as con:
        PaperBroker(con, h.room.owner_id, h.room.prices, h.s.clock).submit(
            OrderRequest(fund_id=h.s.fund_id, ticker=other, side=OrderSide.BUY, quantity=100)
        )
    h.go(first_week(h))
    r = one(next_reviews(h.room), other)
    assert r.status is S.UNAVAILABLE and r.due_from is None and r.cik is None
    assert r.note is not None and r.note.code is NextReviewNoteCode.NO_DECISION
    assert r.note.message == "held with no decision on record: nothing to review it by"


def test_a_trade_waiting_for_a_decision_has_no_date_and_names_the_debate(held: Held) -> None:
    h = held
    quiet_tape(h, {})
    n = first_week(h)
    day = h.go(n)
    h.evidence.planted = [filing_item("0000000001-25-000009", day)]
    cited = h.evidence.planted[0].id
    say_review(
        h.s.transport, "trade",
        trade_answer(h.s.ticker, claim(h.s), "trim", 0.03, cited_evidence=[cited]),
    )  # fmt: skip
    h.s.transport.say(AgentRole.RISK, risk_answer(0.03))
    h.s.transport.say(AgentRole.PM, pm_answer("approve", 0.03))
    [rec] = review_run(h.room).debates
    assert rec.status is DebateStatus.AWAITING_DECISION
    r = one(next_reviews(h.room), h.s.ticker)
    assert r.status is S.UNAVAILABLE and r.due_from is None and r.cik == h.s.cik
    assert r.note is not None and r.note.code is NextReviewNoteCode.OPEN_TRADE
    assert r.note.message == f"a trade on it awaits your decision (debate {rec.proposal.id})"
    decide(h.room, rec.proposal.id, DecisionOutcome.APPROVE)
    waiting = one(next_reviews(h.room), h.s.ticker)
    assert waiting.note is not None and waiting.note.message == "an order in it is waiting to fill"


def test_an_unset_threshold_gives_no_date_for_any_holding(held: Held) -> None:
    h = held
    quiet_tape(h, {})
    h.go(first_week(h))
    cfg = h.room.config
    h.room.config = cfg.model_copy(
        update={"reviews": cfg.reviews.model_copy(update={"every_days": None})}
    )
    r = one(next_reviews(h.room), h.s.ticker)
    assert r.status is S.UNAVAILABLE and r.due_from is None
    assert r.note is not None and r.note.code is NextReviewNoteCode.CONFIG_UNSET
    assert "every_days" in r.note.message


def test_it_writes_nothing_and_asks_no_model(held: Held) -> None:
    h = held
    quiet_tape(h, {})
    h.go(first_week(h))
    with closing(h.room.connect()) as con:
        before = con.execute("SELECT count(*) FROM ledger_events").fetchone()[0]
    calls = len(h.s.transport.sent)
    next_reviews(h.room)
    with closing(h.room.connect()) as con:
        after = con.execute("SELECT count(*) FROM ledger_events").fetchone()[0]
    assert after == before and len(h.s.transport.sent) == calls
