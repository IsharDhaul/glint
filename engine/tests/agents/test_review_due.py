"""Which holdings are due, on a fund's own rows (WT-66 steps 1, 6): each trigger fires on its
planted case and not otherwise, the session's cap holds, and a dry run asks no model and writes
nothing. The rules themselves, as pure functions, are in `test_triggers.py`."""

from contextlib import closing
from datetime import date, timedelta

import duckdb

from glint.agents import inputs as ins
from glint.agents import triggers as tr
from glint.agents.debate import decide, start_and_run
from glint.agents.runner import (
    ReviewRun,
    proposed_this_session,
    review_run,
    reviewed_this_session,
)
from glint.contracts.enums import (
    AgentRole,
    DebateStatus,
    DecisionOutcome,
    OrderSide,
    ReviewTriggerKind,
)
from glint.contracts.fund import OrderRequest
from glint.contracts.room import ProposalRequest
from glint.fund import mandate as mandates
from glint.fund import store as funds
from glint.fund.broker import PaperBroker
from glint.research.store import get_digest
from tests.agents.conftest import (
    Held,
    analyst_answer,
    filing_item,
    hold_answer,
    plain_report,
    pm_answer,
    risk_answer,
    say_review,
    with_closes,
)

K = ReviewTriggerKind


def plan(h: Held) -> ReviewRun:
    """What a run at the clock's session would review: a dry run, which asks no model."""
    return review_run(h.room, dry_run=True)


def kinds(run: ReviewRun, ticker: str) -> set[ReviewTriggerKind]:
    [d] = [d for d in [*run.due, *run.deferred, *run.quiet] if d.ticker == ticker]
    return {t.kind for t in d.triggers}


def quiet_tape(h: Held, moves: dict[int, float]) -> None:
    """Replace the suite company's closes after the fill: a near-flat tape (a tenth of a percent
    either way) with the given cumulative returns since the fill at the given sessions after it,
    each holding until the next. The build's own closes would plant moves of their own."""
    fill = h.room.prices.close(h.s.ticker, h.filled)
    assert fill is not None
    closes: dict[date, float] = {}
    level = 1.0
    days = [d for d in h.s.sessions if d > h.filled]
    for n, day in enumerate(days, start=1):
        level = moves.get(n, level)
        closes[day] = fill * level * (1.001 if n % 2 else 0.999)
    h.room.prices = with_closes(h.room.prices, h.s.ticker, closes)


def first_week(h: Held) -> int:
    n = 0
    while (h.session(n) - h.decided).days < 7:
        n += 1
    return n


# --- Scheduled -------------------------------------------------------------------------------------


def test_a_holding_is_due_a_week_after_its_decision_and_not_before(held: Held) -> None:
    h = held
    quiet_tape(h, {})
    n = first_week(h)
    h.go(n - 1)
    before = plan(h)
    assert before.due == [] and kinds(before, h.s.ticker) == set()
    assert (h.s.clock.session() - h.decided).days < 7
    h.go(n)
    after = plan(h)
    [due] = after.due
    assert due.ticker == h.s.ticker and not due.reviewed and due.last_look == h.decided
    assert kinds(after, h.s.ticker) == {K.SCHEDULED}
    assert due.triggers[0].detail.startswith(f"Not reviewed since {h.decided}, ")

    # Reviewed: the week starts again from the review.
    say_review(h.s.transport, "hold", hold_answer(h.s.ticker))
    review_run(h.room)
    h.go(n + 1)
    assert plan(h).due == [] and plan(h).quiet[0].reviewed
    m = n
    while (h.session(m) - h.session(n)).days < 7:
        m += 1
    h.go(m)
    [again] = plan(h).due
    assert again.triggers[0].detail.startswith(f"Last reviewed {h.session(n)}, ")


# --- New evidence ----------------------------------------------------------------------------------


def test_a_filing_makes_a_holding_due_from_the_session_it_is_available(held: Held) -> None:
    h = held
    quiet_tape(h, {})
    h.evidence.planted = [
        filing_item("0000000001-25-000007", h.decided - timedelta(days=1)),  # before the decision
        filing_item("0000000001-25-000042", h.session(2)),
    ]
    h.go(1)
    assert kinds(plan(h), h.s.ticker) == set()  # not available yet
    h.go(2)
    run = plan(h)
    assert kinds(run, h.s.ticker) == {K.NEW_EVIDENCE}
    assert run.due[0].triggers[0].detail == (
        f"1 filing not yet reviewed: 8-K (2.02, 9.01) available from {h.session(2)}."
    )
    assert h.evidence.items_calls == 0  # the triggers read the filing list, never the text


def test_without_an_evidence_source_the_run_says_filings_were_not_checked(held: Held) -> None:
    h = held
    quiet_tape(h, {})
    h.room.evidence = None
    h.go(1)
    [d] = plan(h).quiet
    assert d.triggers == () and d.notes == ("no evidence source: filings weren't checked",)


# --- Price move ------------------------------------------------------------------------------------


def test_a_two_sigma_close_makes_a_holding_due_once(held: Held) -> None:
    h = held
    quiet_tape(h, {2: 1.08})  # +8% at the second session after the fill, then flat again
    h.go(1)
    assert kinds(plan(h), h.s.ticker) == set()
    h.go(2)
    run = plan(h)
    assert kinds(run, h.s.ticker) == {K.PRICE_MOVE}
    assert f"on {h.session(2)}" in run.due[0].triggers[0].detail
    # Not reviewed that day: the move is still news the day after.
    h.go(3)
    assert K.PRICE_MOVE in kinds(plan(h), h.s.ticker)
    # Reviewed: the same move doesn't make it due again.
    say_review(h.s.transport, "hold", hold_answer(h.s.ticker))
    [rec] = review_run(h.room).debates
    assert K.PRICE_MOVE in {t.kind for t in rec.triggers}
    h.go(4)
    assert kinds(plan(h), h.s.ticker) == set()


def test_a_name_with_too_little_history_is_not_judged_and_the_run_says_so(held: Held) -> None:
    h = held
    quiet_tape(h, {})
    cfg = h.room.config
    long = cfg.reviews.model_copy(update={"move_sessions": 250})  # the build has 253 sessions
    h.room.config = cfg.model_copy(update={"reviews": long})
    h.go(2)
    [d] = plan(h).quiet
    assert d.triggers == ()
    # The fill session and the two after it: three closes since the decision.
    assert d.notes[0].startswith("3 session(s) since the last look couldn't be judged")


# --- Exit trigger near -----------------------------------------------------------------------------


def test_an_exit_trigger_fires_on_coming_near_and_again_on_being_reached(held: Held) -> None:
    h = held
    # The decision kept a stop-loss at −15% since the fill. Walk the close down a point a
    # session (no 2σ move), hold it 4 points short, then take it through.
    steps = {n: 1 - 0.01 * n for n in range(1, 12)}  # −11% at the eleventh session
    quiet_tape(h, {**steps, 14: 0.83})
    h.go(3)
    assert K.EXIT_TRIGGER_NEAR not in kinds(plan(h), h.s.ticker)  # 12 points away
    h.go(11)
    run = plan(h)
    assert K.EXIT_TRIGGER_NEAR in kinds(run, h.s.ticker) and K.PRICE_MOVE not in kinds(
        run, h.s.ticker
    )
    [near] = [t for t in run.due[0].triggers if t.kind is K.EXIT_TRIGGER_NEAR]
    assert near.detail.startswith("A stop-loss at −15.0% since the fill was ")
    assert near.detail.endswith("within 5.0%.")

    # Reviewed while near. It stays near: that is no longer news.
    say_review(h.s.transport, "hold", hold_answer(h.s.ticker))
    review_run(h.room)
    h.go(13)
    assert kinds(plan(h), h.s.ticker) == set()
    # Then a close reaches it.
    h.go(14)
    run = plan(h)
    [fired] = [t for t in run.due[0].triggers if t.kind is K.EXIT_TRIGGER_NEAR]
    assert (
        fired.detail == f"A stop-loss at −15.0% since the fill fired at the {h.session(14)} close."
    )


# --- Brake near ------------------------------------------------------------------------------------


def test_the_fund_coming_near_its_drawdown_brake_makes_every_holding_due(held: Held) -> None:
    h = held
    # A 6% holding can't take a $1M fund near a −15% brake, so tighten both: a brake at −0.5%
    # of NAV, and "near" within 0.2 points of it. The mandate change is a new version.
    with closing(h.room.connect()) as con:
        now = mandates.current_mandate(con, h.room.owner_id, h.s.fund_id)
        tight = now.limits.model_copy(update={"drawdown_brake": -0.005})
        mandates.new_version(con, h.room.owner_id, h.s.fund_id, tight)
        con.commit()
    cfg = h.room.config
    near = cfg.reviews.model_copy(update={"brake_near": 0.002, "move_sigma": 50.0})
    h.room.config = cfg.model_copy(update={"reviews": near})
    quiet_tape(h, {2: 0.94, 4: 0.88})  # the fund: about −0.36%, then about −0.72%

    h.go(1)
    assert kinds(plan(h), h.s.ticker) == set()
    h.go(2)
    run = plan(h)
    assert kinds(run, h.s.ticker) == {K.BRAKE_NEAR}
    assert "within 0.2% of the drawdown brake (−0.5%)" in run.due[0].triggers[0].detail
    say_review(h.s.transport, "hold", hold_answer(h.s.ticker))
    review_run(h.room)
    h.go(3)
    assert kinds(plan(h), h.s.ticker) == set()  # still near: the review already knew
    h.go(4)
    run = plan(h)
    [brake] = [t for t in run.due[0].triggers if t.kind is K.BRAKE_NEAR]
    assert "at or past the drawdown brake" in brake.detail
    # At −12% the holding's own stop-loss (−15%) is near as well: two reasons, one review.
    assert kinds(run, h.s.ticker) == {K.BRAKE_NEAR, K.EXIT_TRIGGER_NEAR}


# --- The cap, and the dry run ------------------------------------------------------------------------


def hold_another(h: Held, cur: duckdb.DuckDBPyConnection, ticker: str, cik: str) -> None:
    """Decide a second position on planted answers, at the clock's session."""
    report_id = plain_report(cur, cik, h.room.user_db)
    with closing(h.room.connect()) as con:
        digest = get_digest(con, h.room.owner_id, report_id)
    assert digest is not None
    key = next(iter(ins.claims_view(digest)))
    h.s.transport.say(AgentRole.ANALYST, analyst_answer(ticker, key, size=0.04))
    h.s.transport.say(AgentRole.RISK, risk_answer(0.04))
    h.s.transport.say(AgentRole.PM, pm_answer("approve", 0.04))
    rec = start_and_run(h.room, ProposalRequest(ticker=ticker))
    assert rec.status is DebateStatus.AWAITING_DECISION, rec.status
    decide(h.room, rec.proposal.id, DecisionOutcome.APPROVE)


def others(cur: duckdb.DuckDBPyConnection, not_ticker: str, n: int) -> list[tuple[str, str]]:
    rows = cur.execute(
        "SELECT primary_ticker, cik FROM companies WHERE primary_ticker IS NOT NULL"
        " AND primary_ticker <> ? AND primary_ticker IN (SELECT DISTINCT ticker FROM prices_daily)"
        " AND sector IS NOT NULL ORDER BY cik LIMIT ?",
        [not_ticker, n],
    ).fetchall()
    return [(str(t), str(c)) for t, c in rows]


def test_the_cap_runs_triggered_names_first_and_leaves_the_rest(
    held: Held, cur: duckdb.DuckDBPyConnection
) -> None:
    h = held
    [(b, b_cik), (c, c_cik)] = others(cur, h.s.ticker, 2)
    hold_another(h, cur, b, b_cik)
    hold_another(h, cur, c, c_cik)
    h.go(1)  # both fill
    cfg = h.room.config
    two = cfg.reviews.model_copy(update={"max_per_session": 2, "move_sigma": 50.0})
    h.room.config = cfg.model_copy(update={"reviews": two})
    # A filing for the smallest position, `c`; nothing for the others. All three then come due
    # on the schedule.
    n = 1
    while (h.session(n) - h.session(0)).days < 7:
        n += 1
    h.evidence.planted = [filing_item("0000000002-25-000001", h.session(n))]
    planted = h.evidence.filings

    def only_c(ticker: str, since: date) -> list[tr.Filing]:
        return planted(ticker, since) if ticker == c else []

    h.evidence.filings = only_c  # type: ignore[method-assign]
    h.go(n)
    run = plan(h)
    # `c` first (something happened), then the longest unreviewed; the third waits.
    assert [d.ticker for d in run.due] == [c, h.s.ticker]
    assert [d.ticker for d in run.deferred] in ([b],)
    assert run.quiet == []

    h.s.transport.sent.clear()
    say_review(h.s.transport, "hold", hold_answer(c))
    say_review(h.s.transport, "hold", hold_answer(h.s.ticker))
    live = review_run(h.room)
    assert [r.proposal.ticker for r in live.debates] == [c, h.s.ticker]
    assert len(h.s.transport.sent) == 2  # two reviews, one model call each
    assert live.cost_usd > 0

    # A second run the same session: the cap is spent, and nothing is asked.
    again = review_run(h.room)
    assert again.due == [] and [d.ticker for d in again.deferred] == [b]
    assert {t for t, why in again.skipped if why == "already reviewed this session"} == {
        c,
        h.s.ticker,
    }
    assert len(h.s.transport.sent) == 2
    # The next session it is `b`'s turn.
    h.go(n + 1)
    assert [d.ticker for d in plan(h).due] == [b]


def test_a_dry_run_asks_no_model_and_writes_nothing(held: Held) -> None:
    h = held
    quiet_tape(h, {})
    day = h.session(first_week(h))
    h.evidence.planted = [filing_item("0000000001-25-000042", day)]
    h.s.clock.set(day)  # the clock moves; the fund is not processed to it
    with closing(h.room.connect()) as con:
        rows = {
            t: con.execute(f"SELECT count(*) FROM {t}").fetchone()[0]
            for t in ("ledger_events", "proposals", "agent_turns", "llm_calls", "nav_snapshots")
        }
    run = plan(h)
    assert run.dry_run and [d.ticker for d in run.due] == [h.s.ticker]
    assert kinds(run, h.s.ticker) == {K.SCHEDULED, K.NEW_EVIDENCE}
    assert run.debates == [] and run.cost_usd == 0
    assert run.notes and run.notes[0].startswith(f"the fund is processed through {h.filled}")
    assert h.s.transport.sent == [] and h.evidence.items_calls == 0
    with closing(h.room.connect()) as con:
        for table, count in rows.items():
            assert con.execute(f"SELECT count(*) FROM {table}").fetchone()[0] == count


def test_a_review_does_not_count_against_the_days_proposals(held: Held) -> None:
    h = held
    quiet_tape(h, {})
    day = h.go(first_week(h))
    say_review(h.s.transport, "hold", hold_answer(h.s.ticker))
    review_run(h.room)
    with closing(h.room.connect()) as con:
        args = (con, h.room.owner_id, h.s.fund_id, day.isoformat())
        assert proposed_this_session(*args) == set()
        assert reviewed_this_session(*args) == {h.s.cik}


def test_a_position_is_read_from_its_decision_and_its_fill(held: Held) -> None:
    h = held
    with closing(h.room.connect()) as con:
        fund = funds.get(con, h.room.owner_id, h.s.fund_id)
        assert ins.position(con, h.room.owner_id, fund, "NOTHELD", h.filled) is None
        # At the decision's own session nothing has filled: there is no position yet.
        assert ins.position(con, h.room.owner_id, fund, h.s.ticker, h.decided) is None
        pos = ins.position(con, h.room.owner_id, fund, h.s.ticker, h.filled)
    assert pos is not None and pos.opened == h.decided and pos.cik == h.s.cik
    assert pos.basis.exit_triggers == ("stop_loss:-0.15",) and pos.basis.fill_session == h.filled
    assert [look.review for look in pos.looks] == [False] and pos.last_look.session == h.decided
    # The decision's digest drew on filings: a review won't show those as new.
    assert pos.seen_accessions
    assert pos.seen_filings == {ins.filing_id(a) for a in pos.seen_accessions}
    assert pos.basis.analyst is not None and pos.basis.analyst.p_thesis == 0.62


def test_a_holding_with_no_decision_on_record_is_listed_not_reviewed(
    held: Held, cur: duckdb.DuckDBPyConnection
) -> None:
    h = held
    quiet_tape(h, {})
    [(other, _)] = others(cur, h.s.ticker, 1)
    # An order placed straight with the broker, as a replay scenario does: no debate, no
    # decision, so nothing a review could measure the holding against.
    with closing(h.room.connect()) as con:
        PaperBroker(con, h.room.owner_id, h.room.prices, h.s.clock).submit(
            OrderRequest(fund_id=h.s.fund_id, ticker=other, side=OrderSide.BUY, quantity=100)
        )
    h.go(first_week(h))
    run = plan(h)
    assert [d.ticker for d in run.due] == [h.s.ticker]
    assert (other, "held with no decision on record: nothing to review it by") in run.skipped
