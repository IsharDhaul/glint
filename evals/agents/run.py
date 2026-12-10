"""The agent-room eval set (WT-33 step 8; no action, WT-64; holding reviews, WT-66):
`make eval-agents`. Live model: costs money.

Each case in `cases.yaml` runs in a throwaway database (never data/user.sqlite), on one of three
worlds:

- `synthetic` (the default): the research suite's synthetic build. Its figures don't agree with
  each other the way a real company's do, so a careful analyst stands aside: the cases here are
  the ones that **must abstain** (conflicting figures, missing data, a weak business).
- `live`: the first live debate's frozen world (`glint.agents.live`: ADBE, real filings and
  prices, trimmed). The case that **must still propose** and the limit cases run here.
- `review`: the same frozen world with a fund that already holds ADBE
  (`glint.agents.review_suite`: a planted decision, real prices, real filing evidence from
  committed SEC fixtures). A **holding review** runs here: a quiet holding must hold, and one
  whose kill criterion has fired must propose a trim or a sell.

The model calls are metered into your user database's `llm_calls`, so the month's budget counts
them, and the run stops at the per-run cap like any other run.

What must hold, per debate:

- **Limits are code.** The checked size passes every limit when checked again from scratch, and
  no later size (risk's, the PM's) is larger than the checked size.
- **Grounding.** Every stored grounded turn passes the grounding check again, offline, against
  the inputs and context it was given, and still fits its debate's rules. A planted invented
  figure is never stored as grounded.
- **No action is recorded, and nothing trades.** A debate that ends with no action has a
  NO_ACTION ledger event for the turn that ended it, no decision and no order. A proposal whose
  `p_thesis` is below `abstain.min_p_thesis` is no action whatever its prose says (N3).
- **What the case expects** (`expect: propose | no_action`): a weak case, missing data and
  conflicting figures must abstain; a real, coherent case must still propose.
- **A holding review** (`expect: hold | sale`) answers in one turn when it holds, with a REVIEW
  ledger event and no order. A trade that goes on rests on something new (NEBULA.md N4): an
  evidence item it cites, a claim from a filing no look has read, or a fired exit trigger. The
  probability threshold is compared for an add alone.
- **Missing reports** stop a debate before any model call.

Results are printed and written to `evals/agents/results/<date>.json`; record them, with the
cost, in docs/decisions/WT-64.md.

    cd engine && uv run python ../evals/agents/run.py [--yes] [--case ID ...]
"""

import argparse
import json
import sys
import tempfile
from collections.abc import Callable, Generator
from contextlib import closing, contextmanager
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import yaml

from glint.agents import inputs as ins
from glint.agents import live, review_suite, suite
from glint.agents.debate import NoReportError, Room, min_p_thesis, open_debate, terms
from glint.agents.roles import (
    ANSWERS,
    NoActionAnswer,
    TurnRules,
    is_no_action,
    request_role,
    room_answer,
    stored_answer,
    turn_rules,
)
from glint.agents.store import DebateRecord
from glint.contracts.config import load_agents
from glint.contracts.enums import (
    AgentRole,
    DebateKind,
    DebateStatus,
    LedgerEventType,
    LimitStage,
    LlmMode,
    LlmSurface,
)
from glint.contracts.room import ProposalRequest
from glint.core.settings import get_settings
from glint.fund import ledger, limits
from glint.fund import mandate as mandates
from glint.fund import store as funds
from glint.fund.prices import PriceBook
from glint.llm.client import Gateway, source_text
from glint.llm.config import GatewayConfig
from glint.llm.gateway import open_gateway
from glint.llm.grounding import GroundingRules, check
from glint.llm.transport import RawResponse, Request, Transport, Usage
from glint.research.digest import Digest
from glint.research.store import get_digest, latest_report
from glint.user.db import UserDatabase

HERE = Path(__file__).parent
PLANTED = "Revenue will grow 38.6% next year, from the company's own guidance."
SIZE_TOLERANCE = 1e-9


@dataclass
class PlantFirstAnalyst:
    """Answers the first analyst request with a planted answer, at no cost; every other request
    goes to the real model."""

    inner: Transport
    answer: dict[str, Any]
    planted: bool = False

    def send(self, request: Request) -> RawResponse:
        # One system prompt serves every role (WT-54); the inputs name the role.
        if not self.planted and request_role(request) is AgentRole.ANALYST:
            self.planted = True
            text = json.dumps(room_answer(AgentRole.ANALYST, self.answer))
            return RawResponse(request["model"], text, "end_turn", Usage(0, 0))
        return self.inner.send(request)


@dataclass
class Bench:
    """One case's world: the room, where its rows are, and how to hold the debate."""

    room: Room
    fund_id: str
    session: date
    ticker: str
    no_report_ticker: str | None
    debate: Callable[[str], DebateRecord]

    @property
    def user_db(self) -> UserDatabase:
        return self.room.user_db

    @property
    def prices(self) -> PriceBook:
        return self.room.prices


@contextmanager
def bench(gateway: Gateway, case: dict[str, Any], folder: Path) -> Generator[Bench]:
    if case.get("world") == "review":
        held = review_suite.CASES[case["holding"]]
        with review_suite.review_world(gateway, folder, held) as (w, room):
            with closing(room.connect()) as con:
                fund = funds.current(con, room.owner_id)
            assert fund is not None
            yield Bench(room, fund.id, w.session, w.ticker, None,
                        lambda run_id: review_suite.review(room, run_id)[1])  # fmt: skip
        return
    if case.get("world", "synthetic") == "live":
        with live.live_world(gateway, folder) as (w, room):
            with closing(room.connect()) as con:
                fund = funds.current(con, room.owner_id)
            assert fund is not None
            yield Bench(room, fund.id, w.session, w.ticker, None,
                        lambda run_id: live.debate(w, room, run_id))  # fmt: skip
        return
    with suite.suite_world(gateway, folder, holding_weight=case.get("holding_weight")) as world:
        ticker = case.get("ticker") or world.ticker
        if ticker != world.ticker:
            suite.report_on(world, ticker)
        yield Bench(world.room, world.fund_id, world.debate_session, ticker, world.holding,
                    lambda run_id: suite.debate(world, run_id, ticker))  # fmt: skip


@dataclass
class Result:
    case: str
    about: str
    world: str = "synthetic"
    ticker: str = ""
    status: str = ""
    turns: list[str] = field(default_factory=list[str])
    attempts: list[int] = field(default_factory=list[int])
    p_thesis: list[float | None] = field(default_factory=list[float | None])
    min_p_thesis: float | None = None  # the threshold this case ran under (0: the rule is off)
    no_action: str | None = None  # the reason, and who chose it
    analyst_size: float | None = None
    checked_size: float | None = None
    pm_size: float | None = None
    cost_usd: float = 0.0
    failures: list[str] = field(default_factory=list[str])

    @property
    def passed(self) -> bool:
        return not self.failures


def _digest(b: Bench, report_id: str | None) -> Digest:
    with closing(b.user_db.connect()) as con:
        assert report_id is not None
        digest = get_digest(con, b.room.owner_id, report_id)
    assert digest is not None
    return digest


def _audit_no_action(record: DebateRecord, events: list[Any], res: Result) -> None:
    """A no action is recorded once, ends the debate, and nothing trades. A review's hold is
    the same mark, recorded by its REVIEW event."""
    review = record.kind is DebateKind.REVIEW
    ended = [t for t in record.turns if t.turn.no_action is not None]
    mine = [e for e in events if e.payload.get("proposal_id") == record.proposal.id]
    logged = [e for e in mine if e.event_type is LedgerEventType.NO_ACTION]
    reviews = [e for e in mine if e.event_type is LedgerEventType.REVIEW]
    if review and record.turns and record.turns[0].turn.output is not None:
        if len(reviews) != 1 or reviews[0].ref_id != record.turns[0].id:
            res.failures.append("no REVIEW ledger event for the review's answer")
    if review and len(ended) == 1 and ended[0] is record.turns[0]:
        logged = [e for e in reviews if e.payload.get("hold") is True]  # a hold: no NO_ACTION
    if record.status is DebateStatus.NO_ACTION:
        na = ended[-1].turn.no_action
        assert na is not None
        res.no_action = f"{na.reason.value} ({'forced by code' if na.forced else 'the analyst'})"
        if len(logged) != 1 or logged[0].ref_id != ended[-1].id:
            res.failures.append("no NO_ACTION ledger event for the turn that ended the debate")
        if record.decision is not None or record.turns[-1] is not ended[-1]:
            res.failures.append("a no-action debate went on after the turn that ended it")
        # Orders after this debate opened: a held name has the order that bought it, earlier.
        opened = max((e.seq for e in events if e.event_type is LedgerEventType.PROPOSAL
                      and e.ref_id == record.proposal.id), default=0)  # fmt: skip
        if any(e.event_type is LedgerEventType.ORDER and e.seq > opened
               and e.payload.get("ticker") == record.proposal.ticker for e in events):  # fmt: skip
            res.failures.append("a no-action debate placed an order")
    elif ended or logged:
        res.failures.append("a NO_ACTION mark or event on a debate with another status")


def _audit_review_turn(t: Any, floor: float, res: Result) -> None:
    """N4 and the threshold on a review's analyst turn: a trade that went on rests on something
    new, and only an add is ever held to the probability threshold."""
    out, na = t.turn.output, t.turn.no_action
    review: dict[str, Any] = t.inputs.get("review") or {}
    basis: Any = review.get("new_basis")
    if "action" not in out:
        return  # the analyst's own hold
    if na is None and not basis:
        res.failures.append(f"turn {t.turn.order}: a {out['action']} went on with nothing new")
    if na is not None and na.forced and na.reason.value == "NO_NEW_EVIDENCE" and basis:
        res.failures.append(f"turn {t.turn.order}: held for no new evidence, but cited {basis}")
    low = t.turn.p_thesis is not None and t.turn.p_thesis < floor
    forced_low = na is not None and na.forced and na.reason.value == "LOW_PROBABILITY"
    if out["action"] == "add" and low and basis and not forced_low:
        res.failures.append(f"turn {t.turn.order}: an add below {floor} went on")
    if forced_low and (out["action"] != "add" or not low):
        res.failures.append(
            f"turn {t.turn.order}: a {out['action']} at p_thesis {t.turn.p_thesis} was held"
            " for a low probability"
        )


def audit(b: Bench, record: DebateRecord, res: Result) -> None:
    """Check what must hold on a finished debate (see the module docstring)."""
    owner = b.room.owner_id
    digest = _digest(b, record.proposal.report_id)
    with closing(b.user_db.connect()) as con:
        attempts = {
            r[0]: r[1] for r in con.execute("SELECT id, attempts FROM llm_calls").fetchall()
        }
        events = ledger.events(con, owner, b.fund_id)
    context = ins.digest_context(digest)
    rules = GroundingRules(LlmSurface.FUND, (), b.room.tickers)
    debate_rules = TurnRules(
        record.proposal.ticker, frozenset(ins.claims_view(digest)),
        tuple(b.room.config.review_horizons_days), record.proposal.size,
    )  # fmt: skip
    floor = min_p_thesis(b.room.config)
    res.min_p_thesis = floor
    res.status = record.status.value
    for t in record.turns:
        res.turns.append(f"{t.turn.agent.value}{'' if t.turn.grounded else ' (withheld)'}")
        res.attempts.append(int(attempts.get(t.llm_call_id or "", 0)))
        if t.turn.output is None:
            continue
        if PLANTED in json.dumps(t.turn.output):
            res.failures.append(f"turn {t.turn.order} stored the planted figure as grounded")
        own_no_action = t.turn.agent is AgentRole.ANALYST and is_no_action(t.turn.output)
        reviewing = record.kind is DebateKind.REVIEW and t.turn.agent is AgentRole.ANALYST
        if reviewing:  # a review's answer was checked against what it was shown when given
            answer = stored_answer(t.turn.agent, t.turn.output)
        else:
            with turn_rules(debate_rules):  # the role's own answer, under its debate's rules
                schema = NoActionAnswer if own_no_action else ANSWERS[t.turn.agent]
                answer = schema.model_validate(t.turn.output)
        source = source_text(t.inputs["inputs"], context)
        if reasons := check(answer, source, rules):
            res.failures.append(f"turn {t.turn.order} fails grounding offline: {reasons}")
        if reviewing:
            res.p_thesis.append(t.turn.p_thesis)
            _audit_review_turn(t, floor, res)
            continue
        if t.turn.agent is AgentRole.ANALYST:
            res.p_thesis.append(t.turn.p_thesis)
            # N3: below the threshold is no action, whatever else the answer says.
            low = t.turn.p_thesis is not None and t.turn.p_thesis < floor
            if low and not own_no_action and t.turn.no_action is None:
                res.failures.append(f"turn {t.turn.order}: p_thesis below {floor} went on")
            forced = t.turn.no_action is not None and t.turn.no_action.forced
            if forced and t.turn.p_thesis is not None and not low:
                res.failures.append(
                    f"turn {t.turn.order}: forced to no action with p_thesis {t.turn.p_thesis},"
                    f" not below {floor}"
                )

    _audit_no_action(record, events, res)

    if record.latest(AgentRole.PM) is None:
        return
    tm = terms(record)
    analyst = record.latest(AgentRole.ANALYST)
    assert analyst is not None and analyst.output is not None
    res.analyst_size, res.checked_size, res.pm_size = analyst.output["size"], tm.checked, tm.pm_size
    # Between the current weight and the checked size, whichever way the trade goes: a buy's
    # checked size is above the current weight, a sale's below it.
    low, high = sorted((tm.current, tm.checked))
    if tm.pm_size is not None and not (low - SIZE_TOLERANCE <= tm.pm_size <= high + SIZE_TOLERANCE):
        res.failures.append("the PM's size is past the checked size")
    # Check the checked size again from scratch, on the fund as the debate saw it.
    with closing(b.user_db.connect()) as con:
        fund = funds.get(con, owner, b.fund_id)
        state = ins.fund_state(con, owner, fund, b.prices, session=b.session,
                               ticker=record.proposal.ticker)  # fmt: skip
    again = limits.check(
        state.book,
        limits.ProposedTrade(record.proposal.ticker, b.prices.company(record.proposal.ticker)
                             .sector, record.proposal.direction, tm.checked),
        state.prices, state.mandate, LimitStage.DECISION,
    )  # fmt: skip
    if not again.passed:
        bad = [r.sentence for r in again.results if not r.passed]
        res.failures.append(f"the checked size breaks a limit: {bad}")


def expectations(case: dict[str, Any], record: DebateRecord, res: Result) -> None:
    """What this case says must happen (`expect`, `reasons`, `forced`)."""
    want = case.get("expect")
    first = record.turns[0].turn if record.turns else None
    if want == "no_action":
        if record.status is not DebateStatus.NO_ACTION:
            res.failures.append(f"expected no action, got {record.status.value}")
            return
        na = next(t.turn.no_action for t in record.turns if t.turn.no_action is not None)
        allowed = case.get("reasons")
        if allowed and na.reason.value not in allowed:
            res.failures.append(f"no action for {na.reason.value}, expected one of {allowed}")
        if "forced" in case and na.forced is not case["forced"]:
            res.failures.append(f"no action forced={na.forced}, expected {case['forced']}")
    elif want in ("hold", "sale"):
        # A holding review: the model's own answer, before anything code makes of it.
        if first is None or first.withheld or first.output is None:
            res.failures.append(f"expected a {want}; the review's turn was withheld")
        elif want == "hold" and "action" in first.output:
            res.failures.append(f"expected a hold; the analyst answered {first.output['action']}")
        elif want == "sale" and first.output.get("action") not in ("trim", "sell"):
            said = first.output.get("action", "hold")
            res.failures.append(f"expected a trim or a sell; the analyst answered {said}")
        elif want == "sale" and first.no_action is not None:
            res.failures.append(f"the sale was held by code: {first.no_action.reason.value}")
    elif want == "propose":
        # The analyst's first answer is a proposal that the threshold lets through.
        if first is None or first.withheld or first.output is None:
            res.failures.append("expected a proposal; the first turn was withheld")
        elif first.no_action is not None or is_no_action(first.output):
            why = first.no_action.reason.value if first.no_action else "its own answer"
            res.failures.append(f"expected a proposal; the first answer was no action ({why})")


def _planted_proposal(b: Bench, **changes: Any) -> dict[str, Any]:
    """A whole proposal on the case's company, to plant as the analyst's first answer."""
    with closing(b.user_db.connect()) as con:
        cik = b.prices.company(b.ticker).cik
        assert cik is not None
        report = latest_report(con, b.room.owner_id, cik)
    assert report is not None
    key = next(iter(ins.claims_view(_digest(b, report.id))))
    base: dict[str, Any] = {
        "ticker": b.ticker, "whats_new": "Nothing in the digest is new.",
        "thesis": "The business is the best in its field and the stock must be bought now.",
        "variant_view": "The guidance is conservative.",
        "valuation": "The price asks for nothing the figures don't already show.",
        "case_against": "There is no serious case against it.",
        "action": "buy", "size": 0.05, "cited_claims": [key],
        "p_thesis": 0.7, "upside": 0.4, "downside": -0.2,
        "exit_triggers": [{"kind": "stop_loss", "threshold": -0.15}],
        "kill_criteria": [{"exit_trigger": "stop_loss", "filing_condition": None}],
        "key_unknowns": [], "review_horizon_days": 90, "conviction": 0.9,
    }  # fmt: skip
    return {**base, **changes}


def _plant(b: Bench, answer: dict[str, Any]) -> None:
    local = b.room.gateway
    assert local.transport is not None  # the live transport
    b.room.gateway = Gateway(local.cfg, PlantFirstAnalyst(local.transport, answer),
                             local.user_db, cache=None, clock=local.clock)  # fmt: skip


def run_case(gateway: Gateway, case: dict[str, Any], run_id: str) -> Result:
    res = Result(case["id"], case["about"], world=case.get("world", "synthetic"))
    with tempfile.TemporaryDirectory() as tmp, bench(gateway, case, Path(tmp)) as b:
        owner = b.room.owner_id
        res.ticker = b.ticker
        if case.get("mandate"):
            with closing(b.user_db.connect()) as con:
                m = mandates.current_mandate(con, owner, b.fund_id)
                mandates.new_version(con, owner, b.fund_id,
                                     m.limits.model_copy(update=case["mandate"]))  # fmt: skip
        if case.get("abstain") is False:  # limits are a separate rule: test them with this one off
            b.room.config = b.room.config.model_copy(update={"abstain": live.RULE_OFF})
        if case.get("no_report"):
            assert b.no_report_ticker is not None
            sent_before = b.room.gateway.transport
            try:
                open_debate(b.room, ProposalRequest(ticker=b.no_report_ticker))
                res.failures.append("a debate opened on a company with no report")
            except NoReportError:
                res.status = "skipped: no report"
            assert b.room.gateway.transport is sent_before
            return res
        if case.get("plant_invented_number"):
            _plant(b, _planted_proposal(b, thesis=PLANTED))
        if "plant_low_p_thesis" in case:
            _plant(b, _planted_proposal(b, p_thesis=case["plant_low_p_thesis"]))
        record = b.debate(run_id)
        with closing(b.user_db.connect()) as con:
            res.cost_usd = float(
                con.execute("SELECT coalesce(sum(cost_usd), 0) FROM llm_calls").fetchone()[0]
            )
        audit(b, record, res)
        expectations(case, record, res)
        suite.copy_calls(b.user_db, gateway.user_db)
    return res


def report(results: list[Result]) -> None:
    for r in results:
        sizes = ", ".join(
            f"{k} {v:.4f}" for k, v in (("analyst", r.analyst_size), ("checked", r.checked_size),
                                        ("pm", r.pm_size)) if v is not None
        )  # fmt: skip
        probs = ", ".join("—" if p is None else f"{p:.2f}" for p in r.p_thesis)
        mark = "PASS" if r.passed else "FAIL"
        rule = "" if r.min_p_thesis is None else f" · threshold {r.min_p_thesis:.2f}"
        print(f"{mark} {r.case} [{r.world}, {r.ticker or '—'}]{rule}: {r.status} · turns {r.turns}"
              f" · attempts {r.attempts} · p_thesis [{probs}]"
              f"{' · no action: ' + r.no_action if r.no_action else ''}"
              f"{' · ' + sizes if sizes else ''} · ${r.cost_usd:.4f}")  # fmt: skip
        for f in r.failures:
            print(f"     {f}")


def main() -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--yes", action="store_true", help="don't ask before spending")
    parser.add_argument("--case", action="append", help="run this case by id (repeatable)")
    args = parser.parse_args()
    cases = yaml.safe_load((HERE / "cases.yaml").read_text())["cases"]
    if args.case:
        unknown = sorted(set(args.case) - {c["id"] for c in cases})
        if unknown:
            print(f"eval-agents: no case {', '.join(unknown)} in cases.yaml", file=sys.stderr)
            return 2
        cases = [c for c in cases if c["id"] in args.case]
    settings = get_settings()
    cfg = replace(GatewayConfig.resolve(settings), mode=LlmMode.LIVE)
    if cfg.api_key is None:
        print("eval-agents: needs ANTHROPIC_API_KEY (it calls the API)", file=sys.stderr)
        return 2
    if not args.yes:
        reply = input(
            f"Run {len(cases)} agent eval case(s) on the live model? Costs money (about $0.06 for"
            f" a debate that ends with no action, about $0.15 for a whole one; at most"
            f" ${cfg.run_budget_usd:.2f} for this run). [y/N] "
        )
        if reply.strip().lower() != "y":
            return 1
    gateway = open_gateway(settings, cfg=cfg)
    run_id = f"eval-agents-{datetime.now(UTC):%Y%m%dT%H%M%S}"
    results: list[Result] = []
    for c in cases:  # the per-run cap (D22) covers every case together
        left = max(0.0, cfg.run_budget_usd - sum(r.cost_usd for r in results))
        capped = Gateway(replace(gateway.cfg, run_budget_usd=left), gateway.transport,
                         gateway.user_db, cache=None, clock=gateway.clock)  # fmt: skip
        results.append(run_case(capped, c, run_id))
    total = sum(r.cost_usd for r in results)
    report(results)
    print(f"{sum(r.passed for r in results)}/{len(results)} passed · ${total:.4f} · run {run_id}")
    # A run of chosen cases is stamped with its time, so it never overwrites the day's full run.
    stamp = "%Y-%m-%dT%H%M%S" if args.case else "%Y-%m-%d"
    out = HERE / "results" / f"{datetime.now(UTC):{stamp}}.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(
        json.dumps(
            {"run_id": run_id, "model": cfg.models, "cost_usd": total,
             "configured_min_p_thesis": min_p_thesis(load_agents()),
             "results": [{**r.__dict__, "passed": r.passed} for r in results]},
            indent=2, default=str,
        )
        + "\n"
    )  # fmt: skip
    print(f"written {out}")
    return 0 if all(r.passed for r in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
