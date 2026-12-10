"""The runner (WT-33 step 6) and the event stream (step 5), on planted answers."""

from contextlib import closing
from dataclasses import replace

import duckdb

from glint.agents import store
from glint.agents.debate import open_debate, run_debate, start_and_run
from glint.agents.events import stream, timeline
from glint.agents.runner import run
from glint.contracts.enums import AgentRole, DebateStatus
from glint.contracts.room import ProposalRequest
from glint.contracts.screen import Screen
from glint.user.repos import SavedScreens
from tests.agents.conftest import Setup, analyst_answer, claim, happy, pm_answer, risk_answer
from tests.llm.test_budget import spend


def save_screen(s: Setup) -> None:
    with closing(s.room.connect()) as con:
        SavedScreens(con, s.room.owner_id).create(
            "Everything", Screen(name="Everything", limit=60).model_dump(mode="json")
        )


def test_the_run_skips_names_without_a_report_and_debates_the_rest(
    setup: Setup, cur: duckdb.DuckDBPyConnection
) -> None:
    s = setup
    save_screen(s)
    happy(s)
    result = run(s.room, cur)
    assert [d.proposal.ticker for d in result.debates] == [s.ticker]
    assert result.debates[0].status is DebateStatus.AWAITING_DECISION
    skipped = dict(result.skipped)
    assert len(skipped) >= 1 and all("report" in why for why in skipped.values())
    assert result.cost_usd > 0
    # Every call of the run shares its run id (one per-run budget, D22).
    with closing(s.room.connect()) as con:
        ids = {r[0] for r in con.execute("SELECT run_id FROM llm_calls").fetchall()}
    assert ids == {result.run_id}

    again = run(s.room, cur)  # same session: the company was debated already
    assert again.debates == []
    assert dict(again.skipped)[s.ticker] == "already debated this session"


def test_the_run_stops_at_the_day_s_quota(setup: Setup, cur: duckdb.DuckDBPyConnection) -> None:
    s = setup
    save_screen(s)
    debate = s.room.config.debate.model_copy(update={"max_proposals_per_day": 1})
    s.room.config = s.room.config.model_copy(update={"debate": debate})
    happy(s)
    open_debate(s.room, ProposalRequest(ticker=s.ticker))  # today's one proposal, by hand
    result = run(s.room, cur)
    assert result.debates == [] and result.stopped == "the day's quota of 1 proposals is met"


def test_the_run_stops_at_the_run_budget(setup: Setup, cur: duckdb.DuckDBPyConnection) -> None:
    s = setup
    save_screen(s)
    s.room.gateway.cfg = replace(s.room.gateway.cfg, run_budget_usd=0.0001)
    s.transport.say(AgentRole.ANALYST, analyst_answer(s.ticker, claim(s)))
    result = run(s.room, cur)
    assert len(result.debates) == 1
    [turn] = result.debates[0].turns
    assert turn.turn.withheld and turn.inputs["withheld_because"] == "run_budget"
    assert result.stopped is not None and "budget" in result.stopped
    assert s.transport.sent == []  # refused before anything was sent


def _spent(s: Setup, usd: float) -> None:
    spend(s.room.user_db, usd, at=s.room.gateway.clock())


def test_the_spend_ladders_essential_step_stops_the_nightly_run(
    setup: Setup, cur: duckdb.DuckDBPyConnection
) -> None:
    # WT-68: the run's debates are scheduled work; at $48 month to date only work a person
    # starts runs. The run says why, sends nothing and writes one ladder event.
    s = setup
    save_screen(s)
    happy(s)
    _spent(s, 48.0)
    result = run(s.room, cur)
    assert result.debates == [] and s.transport.sent == []
    assert result.stopped is not None and "essential" in result.stopped
    with closing(s.room.connect()) as con:
        steps = con.execute("SELECT step, ref_kind FROM llm_ladder_events").fetchall()
    assert [tuple(r) for r in steps] == [("essential", "fund")]


def test_at_the_reduce_step_the_nightly_run_still_debates(
    setup: Setup, cur: duckdb.DuckDBPyConnection
) -> None:
    s = setup
    save_screen(s)
    happy(s)
    _spent(s, 40.0)
    result = run(s.room, cur)
    assert [d.proposal.ticker for d in result.debates] == [s.ticker]


def test_a_debate_a_person_starts_runs_at_the_essential_step(setup: Setup) -> None:
    s = setup
    happy(s)
    _spent(s, 48.0)
    record = start_and_run(s.room, ProposalRequest(ticker=s.ticker))  # --ticker, or the page
    assert record.status is DebateStatus.AWAITING_DECISION and s.transport.sent


def test_the_run_without_a_model_proposes_nothing(
    setup: Setup, cur: duckdb.DuckDBPyConnection
) -> None:
    s = setup
    save_screen(s)
    s.room.gateway.transport = None
    result = run(s.room, cur)
    assert result.debates == [] and "ANTHROPIC_API_KEY" in (result.stopped or "")


def test_the_stream_sends_each_item_once_then_ends(setup: Setup) -> None:
    s = setup
    happy(s)
    opened = open_debate(s.room, ProposalRequest(ticker=s.ticker))
    pid = opened.proposal.id
    reads = 0

    def read() -> store.DebateRecord:
        nonlocal reads
        reads += 1
        if reads == 2:  # the debate runs while the stream polls
            run_debate(s.room, pid)
        with closing(s.room.connect()) as con:
            return store.read(con, s.room.owner_id, pid)

    clock = iter(range(1000))
    chunks = list(stream(read, poll=0, timeout=3, sleep=lambda _: None,
                         monotonic=lambda: float(next(clock))))  # fmt: skip
    kinds = [c.split("\n", 1)[0].removeprefix("event: ") for c in chunks]
    assert kinds[0] == "status"  # running, before any turn
    assert kinds.count("turn") == 4 and kinds.count("check") == 2
    assert kinds[-1] == "status" and '"awaiting_decision"' in chunks[-1]  # then the timeout


def test_a_withheld_turn_streams_without_its_text(setup: Setup) -> None:
    s = setup
    bad = analyst_answer(s.ticker, claim(s), thesis="Margins will reach 61.2% next year.")
    s.transport.say(AgentRole.ANALYST, bad, bad)
    opened = open_debate(s.room, ProposalRequest(ticker=s.ticker))
    rec = run_debate(s.room, opened.proposal.id)
    [(_, ev)] = timeline(rec)
    assert ev.turn is not None and ev.turn.withheld and ev.turn.output is None
    assert "61.2" not in ev.model_dump_json()


def test_pm_reject_still_awaits_you(setup: Setup) -> None:
    s = setup
    c = claim(s)
    s.transport.say(AgentRole.ANALYST, analyst_answer(s.ticker, c, size=0.05))
    s.transport.say(AgentRole.RISK, risk_answer(0.05, concerns=[]))
    s.transport.say(AgentRole.PM, pm_answer("reject", 0.0, exit_triggers=[]))
    opened = open_debate(s.room, ProposalRequest(ticker=s.ticker))
    rec = run_debate(s.room, opened.proposal.id)
    assert rec.status is DebateStatus.AWAITING_DECISION
