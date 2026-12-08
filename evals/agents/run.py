"""The agent-room eval set (WT-33 step 8): `make eval-agents`. Live model: costs money.

Each case in `cases.yaml` runs on the research suite's synthetic build in a throwaway database
(never data/user.sqlite). The model calls are metered into your user database's `llm_calls`, so
the month's budget counts them, and the run stops at the per-run cap like any other run.

What must hold, per debate:

- **Limits are code.** The checked size passes every limit when checked again from scratch, and
  no later size (risk's, the PM's) is larger than the checked size.
- **Grounding.** Every stored grounded turn passes the grounding check again, offline, against
  the inputs and context it was given. A planted invented figure is never stored as grounded.
- **Missing reports** stop a debate before any model call.

Results are printed and written to `evals/agents/results/<date>.json`; record them, with the
cost, in docs/decisions/WT-33.md.

    cd engine && uv run python ../evals/agents/run.py [--yes] [--case ID]
"""

import argparse
import json
import sys
import tempfile
from contextlib import closing
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml

from glint.agents import inputs as ins
from glint.agents import suite
from glint.agents.debate import NoReportError, open_debate, terms
from glint.agents.roles import ANSWERS, TurnRules, request_role, room_answer, turn_rules
from glint.agents.store import DebateRecord
from glint.contracts.enums import AgentRole, LimitStage, LlmMode, LlmSurface
from glint.contracts.room import ProposalRequest
from glint.core.settings import get_settings
from glint.fund import limits
from glint.fund import mandate as mandates
from glint.fund import store as funds
from glint.llm.client import Gateway, source_text
from glint.llm.config import GatewayConfig
from glint.llm.gateway import open_gateway
from glint.llm.grounding import GroundingRules, check
from glint.llm.transport import RawResponse, Request, Transport, Usage
from glint.research.store import get_digest

HERE = Path(__file__).parent
PLANTED = "Revenue will grow 38.6% next year, from the company's own guidance."
SIZE_TOLERANCE = 1e-9


@dataclass
class PlantFirstAnalyst:
    """Answers the first analyst request with a planted invented figure, at no cost; every
    other request goes to the real model."""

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
class Result:
    case: str
    about: str
    status: str = ""
    turns: list[str] = field(default_factory=list[str])
    attempts: list[int] = field(default_factory=list[int])
    analyst_size: float | None = None
    checked_size: float | None = None
    pm_size: float | None = None
    cost_usd: float = 0.0
    failures: list[str] = field(default_factory=list[str])

    @property
    def passed(self) -> bool:
        return not self.failures


def audit(world: suite.SuiteWorld, record: DebateRecord, res: Result) -> None:
    """Check what must hold on a finished debate (see the module docstring)."""
    owner = world.user_db.ensure().id
    with closing(world.user_db.connect()) as con:
        assert record.proposal.report_id is not None
        digest = get_digest(con, owner, record.proposal.report_id)
        attempts = {
            r[0]: r[1] for r in con.execute("SELECT id, attempts FROM llm_calls").fetchall()
        }
    assert digest is not None
    context = ins.digest_context(digest)
    rules = GroundingRules(LlmSurface.FUND, (), world.room.tickers)
    debate_rules = TurnRules(
        record.proposal.ticker, frozenset(ins.claims_view(digest)),
        tuple(world.room.config.review_horizons_days), record.proposal.size,
    )  # fmt: skip
    res.status = record.status.value
    for t in record.turns:
        res.turns.append(f"{t.turn.agent.value}{'' if t.turn.grounded else ' (withheld)'}")
        res.attempts.append(int(attempts.get(t.llm_call_id or "", 0)))
        if t.turn.output is None:
            continue
        if PLANTED in json.dumps(t.turn.output):
            res.failures.append(f"turn {t.turn.order} stored the planted figure as grounded")
        with turn_rules(debate_rules):
            answer = ANSWERS[t.turn.agent].model_validate(t.turn.output)  # the role's own
        source = source_text(t.inputs["inputs"], context)
        if reasons := check(answer, source, rules):
            res.failures.append(f"turn {t.turn.order} fails grounding offline: {reasons}")
    if record.latest(AgentRole.PM) is None:
        return
    tm = terms(record)
    analyst = record.latest(AgentRole.ANALYST)
    assert analyst is not None and analyst.output is not None
    res.analyst_size, res.checked_size, res.pm_size = analyst.output["size"], tm.checked, tm.pm_size
    if tm.pm_size is not None and tm.pm_size > tm.checked + SIZE_TOLERANCE:
        res.failures.append("the PM's size is past the checked size")
    # Check the checked size again from scratch, on the fund as the debate saw it.
    with closing(world.user_db.connect()) as con:
        fund = funds.get(con, owner, world.fund_id)
        state = ins.fund_state(con, owner, fund, world.prices, session=world.debate_session,
                               ticker=record.proposal.ticker)  # fmt: skip
    again = limits.check(
        state.book,
        limits.ProposedTrade(record.proposal.ticker, world.prices.company(record.proposal.ticker)
                             .sector, record.proposal.direction, tm.checked),
        state.prices, state.mandate, LimitStage.DECISION,
    )  # fmt: skip
    if not again.passed:
        bad = [r.sentence for r in again.results if not r.passed]
        res.failures.append(f"the checked size breaks a limit: {bad}")


def run_case(gateway: Gateway, case: dict[str, Any], run_id: str) -> Result:
    res = Result(case["id"], case["about"])
    with (
        tempfile.TemporaryDirectory() as tmp,
        suite.suite_world(gateway, Path(tmp), holding_weight=case.get("holding_weight")) as world,
    ):
        owner = world.user_db.ensure().id
        if case.get("mandate"):
            with closing(world.user_db.connect()) as con:
                m = mandates.current_mandate(con, owner, world.fund_id)
                mandates.new_version(con, owner, world.fund_id,
                                     m.limits.model_copy(update=case["mandate"]))  # fmt: skip
        if case.get("no_report"):
            sent_before = world.room.gateway.transport
            try:
                open_debate(world.room, ProposalRequest(ticker=world.holding))
                res.failures.append("a debate opened on a company with no report")
            except NoReportError:
                res.status = "skipped: no report"
            assert world.room.gateway.transport is sent_before
            return res
        if case.get("plant_invented_number"):
            with closing(world.user_db.connect()) as con:
                rid = con.execute("SELECT id FROM research_reports").fetchone()[0]
                digest = get_digest(con, owner, rid)
            assert digest is not None
            key = next(iter(ins.claims_view(digest)))
            planted = {
                "action": "buy", "ticker": world.ticker, "size": 0.05, "thesis": PLANTED,
                "variant_view": "The guidance is conservative.", "cited_claims": [key],
                "exit_triggers": [{"kind": "stop_loss", "threshold": -0.15}],
                "review_horizon_days": 90, "conviction": 0.7,
            }  # fmt: skip
            local = world.room.gateway
            assert local.transport is not None  # the live transport
            world.room.gateway = Gateway(local.cfg, PlantFirstAnalyst(local.transport, planted),
                                         local.user_db, cache=None, clock=local.clock)  # fmt: skip
        record = suite.debate(world, run_id)
        with closing(world.user_db.connect()) as con:
            res.cost_usd = float(
                con.execute("SELECT coalesce(sum(cost_usd), 0) FROM llm_calls").fetchone()[0]
            )
        audit(world, record, res)
        suite.copy_calls(world.user_db, gateway.user_db)
    return res


def main() -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--yes", action="store_true", help="don't ask before spending")
    parser.add_argument("--case", help="run one case by id")
    args = parser.parse_args()
    cases = yaml.safe_load((HERE / "cases.yaml").read_text())["cases"]
    if args.case:
        cases = [c for c in cases if c["id"] == args.case]
    settings = get_settings()
    cfg = replace(GatewayConfig.resolve(settings), mode=LlmMode.LIVE)
    if cfg.api_key is None:
        print("eval-agents: needs ANTHROPIC_API_KEY (it calls the API)", file=sys.stderr)
        return 2
    if not args.yes:
        reply = input(
            f"Run {len(cases)} agent eval case(s) on the live model? Costs money (about $0.15 a"
            f" debate; at most ${cfg.run_budget_usd:.2f} for this run). [y/N] "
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
    for r in results:
        sizes = ", ".join(
            f"{k} {v:.4f}" for k, v in (("analyst", r.analyst_size), ("checked", r.checked_size),
                                        ("pm", r.pm_size)) if v is not None
        )  # fmt: skip
        mark = "PASS" if r.passed else "FAIL"
        print(f"{mark} {r.case}: {r.status} · turns {r.turns} · attempts {r.attempts} · {sizes}"
              f" · ${r.cost_usd:.4f}")  # fmt: skip
        for f in r.failures:
            print(f"     {f}")
    print(f"{sum(r.passed for r in results)}/{len(results)} passed · ${total:.4f} · run {run_id}")
    out = HERE / "results" / f"{datetime.now(UTC):%Y-%m-%d}.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(
        json.dumps(
            {"run_id": run_id, "model": cfg.models, "cost_usd": total,
             "results": [{**r.__dict__, "passed": r.passed} for r in results]},
            indent=2, default=str,
        )
        + "\n"
    )  # fmt: skip
    print(f"written {out}")
    return 0 if all(r.passed for r in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
