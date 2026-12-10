"""The holding-review recording suite (WT-66): `glint llm record glint.agents.review_suite:run`
(about $0.25).

Two reviews of a holding in ADBE on the first live debate's frozen world (`glint.agents.live`:
real filings and prices, trimmed), each in its own throwaway fund, both at the world's last
session, 2026-12-03:

- **quiet**: bought on a decision of 2026-11-17. Nothing has been filed since and the shares
  are a few percent below the fill, so only the schedule makes it due. Hold is the expected
  answer.
- **fired**: bought on a decision of 2026-09-03. By 2026-12-03 the shares had closed more than
  15% below the fill, so the decision's stop-loss, which is also its first kill criterion, has
  fired, and Adobe's two September 8-Ks (a Regulation FD release and the third-quarter results)
  are evidence the fund has not read. A trim or a sell is the expected answer, and it goes on to
  the risk manager and the PM.

**What is planted, and what is real.** The decision that opens each position is planted here:
its answers are written below and played by a local transport at no cost, so the reviews have a
decision to rest on. Its prose says so, and none of it reaches a review (NEBULA.md N5): a review
reads the decision's size, probability, exit trigger, kill criteria and key unknown as fields.
The decision is given the world's December digest whatever its date, because the world has one
digest. Everything a review reads besides is real: the digest, the prices, and the evidence,
which is `glint evidence`'s own report over the committed SEC fixtures (the 8-Ks' text in
`tests/fixtures/sec-text`, the filing index in `tests/evidence/fixtures`). Nothing fictional is
attached to the company (principle 13).

**Where rows go.** As `glint.agents.suite`: a throwaway database, never `data/user.sqlite`
(principle 9). The gateway's rows for the recorded calls are copied back so the month's spend
counts; the planted decision's rows are not (no model was asked).
"""

import json
import shutil
import tempfile
import zipfile
from collections.abc import Generator
from contextlib import closing, contextmanager
from dataclasses import dataclass, replace
from datetime import date, time, timedelta
from pathlib import Path
from typing import Any

from glint.agents import inputs as ins
from glint.agents import suite
from glint.agents.debate import Room, decide, open_debate, run_debate
from glint.agents.live import LiveWorld, load_world
from glint.agents.roles import room_answer
from glint.agents.runner import ReviewRun, SecEvidence, review_run
from glint.agents.store import DebateRecord
from glint.contracts.enums import AgentRole, DebateStatus, DecisionOutcome
from glint.contracts.room import ProposalRequest
from glint.core.errors import GlintError
from glint.core.http import SecGateway
from glint.core.paths import Paths
from glint.fixtures.sec_text import FIXTURE_DIR, materialize
from glint.fund import engine
from glint.fund import store as funds
from glint.fund.clock import ReplayClock
from glint.fund.ledger import WALL, Recorder
from glint.fund.prices import PriceBook
from glint.llm.batch import NEW_YORK
from glint.llm.client import Completion, Gateway
from glint.llm.gateway import make_batch_transport
from glint.llm.transport import RawResponse, Request, Usage
from glint.research.store import save_report
from glint.user.db import UserDatabase

SUITE = "agents_review_suite_run"  # the recordings folder `resolve_suite` names for this module
EVIDENCE_FIXTURES = FIXTURE_DIR.parent.parent / "evidence" / "fixtures"
"""WT-65's trimmed SEC filing index (real submissions for AAPL and ADBE, and the ticker file)."""
FILINGS = ("ADBE-8-K-2026-06", "ADBE-8-K-7.01", "ADBE-8-K-2026-09")
"""ADBE's 8-K fixtures (`glint fixtures sec-text`): every 8-K the reviews' windows reach."""
BULK_DAY = "2026-12-09"  # the folder the offline SEC download is written under
STOP_LOSS = -0.15
KILL_CONDITION = "Adobe lowers its revenue target for the fiscal year."
PLANTED_BY = "a person (planted by the review suite)"
NOTE = "Planted by the review suite, not a model's answer."


@dataclass(frozen=True)
class Case:
    name: str
    decided: date  # the session the planted decision is made at; it fills at the next close
    about: str


CASES: dict[str, Case] = {
    "quiet": Case(
        "quiet",
        date(2026, 11, 17),
        "Bought 16 days ago; nothing filed since, the stop-loss far away. Due on the schedule.",
    ),
    "fired": Case(
        "fired",
        date(2026, 9, 3),
        "Bought in September; the stop-loss at −15% has fired and two 8-Ks are unread.",
    ),
}


@dataclass
class _Planted:
    """Plays the planted decision's answers in order. No model is asked, and nothing is
    recorded: this is not the suite's transport."""

    answers: list[str]

    def send(self, request: Request) -> RawResponse:
        return RawResponse(
            model=request["model"], text=self.answers.pop(0), stop_reason="end_turn",
            usage=Usage(0, 0),
        )  # fmt: skip


def planted_decision(ticker: str, claim: str) -> list[dict[str, Any]]:
    """The analyst's, the risk manager's and the PM's answers for the decision that opens the
    position, in the room's format. The prose carries no figure, so it grounds on any digest."""
    stop = {"kind": "stop_loss", "threshold": STOP_LOSS}
    analyst = {
        "ticker": ticker,
        "whats_new": NOTE,
        "thesis": f"{NOTE} Recurring revenue and cash generation support owning the shares.",
        "variant_view": f"{NOTE} The filings show less disruption than the price implies.",
        "valuation": f"{NOTE} The price asks for little growth.",
        "case_against": f"{NOTE} Newer tools could take share from the creative products.",
        "action": "buy",
        "size": 0.05,
        "cited_claims": [claim],
        "p_thesis": 0.6,
        "upside": 0.3,
        "downside": -0.2,
        "exit_triggers": [stop],
        "kill_criteria": [
            {"exit_trigger": "stop_loss", "filing_condition": None},
            {"exit_trigger": None, "filing_condition": KILL_CONDITION},
        ],
        "key_unknowns": [
            {
                "question": "Does subscription revenue keep growing at its recent rate?",
                "resolved_by": "The next quarterly results.",
            }
        ],
        "review_horizon_days": 90,
        "conviction": 0.6,
    }
    risk: dict[str, Any] = {"concerns": [], "max_size": 0.05, "reasons": NOTE}
    pm = {"outcome": "approve", "size": 0.05, "exit_triggers": [stop], "reasons": NOTE}
    return [
        room_answer(AgentRole.ANALYST, analyst),
        room_answer(AgentRole.RISK, risk),
        room_answer(AgentRole.PM, pm),
    ]


class _Offline(SecGateway):
    """The SEC gateway the suite hands `glint evidence`: every filing it needs is a committed
    fixture, so opening it means a fixture is missing, and the suite stops there. Never the
    network, in recording or in replay."""

    def __init__(self) -> None:
        raise GlintError("the review suite reads committed SEC fixtures only: one is missing")


def offline_evidence(raw: Path, prices: PriceBook, labeller: Gateway | None) -> SecEvidence:
    """WT-65's evidence over the committed fixtures, laid out in `raw` as a download leaves
    them: the filing index as the bulk zip, the 8-Ks' documents as fetched."""
    folder = raw / "sec" / BULK_DAY
    folder.mkdir(parents=True, exist_ok=True)
    shutil.copy(EVIDENCE_FIXTURES / "company_tickers_exchange.json", folder)
    with zipfile.ZipFile(folder / "submissions.zip", "w") as zf:
        for p in sorted(EVIDENCE_FIXTURES.glob("CIK*.json")):
            zf.writestr(p.name, p.read_bytes())
    (folder / "manifest.json").write_text("{}")
    for name in FILINGS:
        materialize(FIXTURE_DIR / name, raw)
    paths = Paths(raw_dir=raw, db_dir=raw / "no-database")
    return SecEvidence(paths=paths, prices=prices, labeller=labeller, sec=_Offline)


@contextmanager
def review_world(
    gateway: Gateway,
    folder: Path,
    case: Case,
    *,
    world: LiveWorld | None = None,
    rec: Recorder = WALL,
) -> Generator[tuple[LiveWorld, Room]]:
    """The frozen world in `folder`, with a fund that has held ADBE since `case.decided` (a
    planted decision, filled at the next close) and the clock at the world's last session.
    `gateway` answers the review (metering moves to the throwaway database)."""
    w = world or load_world()
    prices = w.prices()
    user_db = UserDatabase(folder / "user.sqlite")
    owner = user_db.ensure().id
    with closing(user_db.connect()) as con:
        save_report(con, owner, w.report, w.digest, w.narrative)
        fund = funds.start(
            con, owner, inception=case.decided, capital=w.starting_capital, name=w.fund_name,
            rec=rec,
        )  # fmt: skip
        engine.advance(con, owner, fund.id, prices, case.decided, rec=rec)
    local = suite._local_gateway(gateway, user_db)  # pyright: ignore[reportPrivateUsage]
    claim = next(iter(ins.claims_view(w.digest)))
    answers = [json.dumps(a) for a in planted_decision(w.ticker, claim)]
    clock = ReplayClock(prices.calendar, case.decided)
    room = Room(
        user_db=user_db,
        prices=prices,
        gateway=Gateway(local.cfg, _Planted(answers), user_db, cache=None, clock=local.clock),
        clock=clock,
        tickers=lambda t: t in w.known_tickers,
        run_id=f"planted-{case.name}",
        rec=rec,
    )
    request = ProposalRequest(ticker=w.ticker, report_id=w.report.id)
    decided = run_debate(room, open_debate(room, request).proposal.id)
    if decided.status is not DebateStatus.AWAITING_DECISION:
        raise RuntimeError(f"the planted decision stopped at {decided.status.value}")
    decide(room, decided.proposal.id, DecisionOutcome.APPROVE, actor=PLANTED_BY)
    clock.set(w.session)
    with closing(user_db.connect()) as con:
        engine.advance(con, owner, fund.id, prices, w.session, rec=rec)
    room.gateway = local
    room.run_id = None
    room.evidence = offline_evidence(folder / "raw", prices, local)
    yield w, room


def review(room: Room, run_id: str) -> tuple[ReviewRun, DebateRecord]:
    """One `glint fund review` run on the world's one holding."""
    room.run_id = run_id
    result = review_run(room)
    if len(result.debates) != 1:
        raise RuntimeError(
            f"the suite expected one review; due {[d.ticker for d in result.due]}, skipped"
            f" {result.skipped}, stopped: {result.stopped}"
        )
    return result, result.debates[0]


def copy_run_calls(source: UserDatabase, target: UserDatabase, run_id: str) -> int:
    """Copy the run's `llm_calls` rows into the target database under its owner, so the month's
    spend counts. The planted decision's rows stay behind: no model was asked for them."""
    owner = target.ensure().id
    with closing(source.connect()) as src, closing(target.connect()) as dst:
        cur = src.execute("SELECT * FROM llm_calls WHERE run_id = ?", (run_id,))
        cols = [d[0] for d in cur.description if d[0] != "owner_id"]
        rows = cur.fetchall()
        if not rows:
            return 0
        with dst:
            dst.executemany(
                f"INSERT OR IGNORE INTO llm_calls (owner_id, {', '.join(cols)})"
                f" VALUES (?, {', '.join('?' for _ in cols)})",
                [(owner, *(r[c] for c in cols)) for r in rows],
            )
    return len(rows)


def run(gateway: Gateway, run_id: str) -> list[Completion[Any]]:
    """Both reviews, each in its own world: every model call the replay tests make."""
    completions: list[Completion[Any]] = []
    for case in CASES.values():
        with (
            tempfile.TemporaryDirectory() as tmp,
            review_world(gateway, Path(tmp), case) as (_, room),
        ):
            room.on_completion = completions.append
            review(room, run_id)
            copy_run_calls(room.user_db, gateway.user_db, run_id)
    return completions


BATCH_SUITE = "agents_review_suite_run_batch"  # `resolve_suite`'s folder for `run_batch`


def run_batch(gateway: Gateway, run_id: str) -> list[Completion[Any]]:
    """The quiet review through the batch path (WT-68): its analyst turn sent as a real Message
    Batch at half price. `glint llm record glint.agents.review_suite:run_batch` (about $0.03).

    The deadline is an hour from now whatever the hour (config's 08:30 is for the morning run),
    so the recording doesn't depend on when it is made."""
    transport = make_batch_transport(gateway.cfg, BATCH_SUITE)
    completions: list[Completion[Any]] = []
    with (
        tempfile.TemporaryDirectory() as tmp,
        review_world(gateway, Path(tmp), CASES["quiet"]) as (_, room),
    ):
        room.on_completion = completions.append
        room.gateway.cfg = replace(room.gateway.cfg, batch_deadline=_an_hour_on(room.gateway))
        room.run_id = run_id
        result = review_run(room, batch=transport)
        if len(result.debates) != 1 or not any(n.startswith("batch ") for n in result.notes):
            raise RuntimeError(f"the batch suite expected one batched review: {result.notes}")
        copy_run_calls(room.user_db, gateway.user_db, run_id)
    return completions


def _an_hour_on(gateway: Gateway) -> time:
    local = gateway.clock().astimezone(NEW_YORK)
    return min(local + timedelta(hours=1), local.replace(hour=23, minute=59)).time()
