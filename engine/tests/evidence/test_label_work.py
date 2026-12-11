"""Guidance labels carry their caller's `Work` (WT-68's spend ladder), on real fixtures with the
labels replayed from `glint llm record glint.evidence.suite:run`. No network, no model.

- Every kind of work reaches the gateway as the caller gave it.
- A person's `glint evidence` is `requested`: never held back, at any step.
- Scheduled or review work is held back at its step: the release stays unlabelled with the
  gateway's plain reason (`spend_ladder`), one ladder event, nothing sent, nothing guessed. The
  filing and the release's headline are still evidence; a review reads the filing as unread.
"""

import asyncio
import json
from contextlib import closing
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

import glint.evidence.cli as ecli
from glint.agents.runner import SecEvidence
from glint.cli import app
from glint.core.http import SecGateway
from glint.core.paths import Paths
from glint.core.settings import Settings
from glint.evidence.availability import Calendar
from glint.evidence.guidance import PURPOSE
from glint.evidence.models import EvidenceKind, EvidenceReport
from glint.evidence.service import build_report
from glint.llm.client import Gateway
from glint.llm.ladder import Work
from tests.evidence.conftest import NOW, price_book, replay_gateway
from tests.llm.test_budget import spend

Q3 = "0000796343-26-000147"  # ADBE's third-quarter 8-K; its release has a recorded label
SINCE = date(2026, 9, 10)


def _no_gateway() -> SecGateway:
    raise AssertionError("opened the SEC gateway although every document was cached")


def _report(paths: Paths, calendar: Calendar, labeller: Gateway, work: Work) -> EvidenceReport:
    return asyncio.run(
        build_report(
            "ADBE", SINCE, paths=paths, calendar=calendar, sec=_no_gateway, labeller=labeller,
            work=work,
        )
    )  # fmt: skip


def _spy(gateway: Gateway) -> list[Work]:
    """The `work` of every call the gateway is asked."""
    seen: list[Work] = []
    real = gateway.complete

    def complete(**kw: Any) -> Any:
        seen.append(kw["work"])
        return real(**kw)

    gateway.complete = complete  # type: ignore[method-assign]
    return seen


def _ladder_events(gateway: Gateway) -> list[tuple[str, str, str, str]]:
    with closing(gateway.user_db.connect()) as con:
        rows = con.execute(
            "SELECT step, purpose, ref_kind, ref_id FROM llm_ladder_events ORDER BY created_at"
        ).fetchall()
    return [(str(r[0]), str(r[1]), str(r[2]), str(r[3])) for r in rows]


def _label_calls(gateway: Gateway) -> int:
    with closing(gateway.user_db.connect()) as con:
        row = con.execute("SELECT COUNT(*) FROM llm_calls WHERE purpose = ?", (PURPOSE,)).fetchone()
    return int(row[0])


@pytest.mark.parametrize("work", list(Work))
def test_each_work_kind_reaches_the_gateway(
    work: Work, evidence_paths: Paths, calendar: Calendar, tmp_path: Path
) -> None:
    gw = replay_gateway(tmp_path)
    seen = _spy(gw)
    r = _report(evidence_paths, calendar, gw, work)
    assert [lr.status for lr in r.labels] == ["labelled"]
    assert seen == [work]


@pytest.mark.parametrize(
    ("work", "spent", "step"),
    [
        (Work.SCHEDULED, 40.0, None),  # scheduled work runs at reduce …
        (Work.SCHEDULED, 48.0, "essential"),  # … and stops at essential
        (Work.REVIEW, 40.0, "reduce"),  # a routine review's label stops at reduce
        (Work.REVIEW_TRIGGERED, 40.0, None),
        (Work.REVIEW_TRIGGERED, 48.0, "essential"),
        (Work.REQUESTED, 48.0, None),  # a person's: never
    ],
)
def test_a_label_is_held_back_at_its_work_s_step_with_its_reason(
    work: Work,
    spent: float,
    step: str | None,
    *,
    evidence_paths: Paths,
    calendar: Calendar,
    tmp_path: Path,
) -> None:
    gw = replay_gateway(tmp_path)
    spend(gw.user_db, spent, at=NOW)
    r = _report(evidence_paths, calendar, gw, work)
    [run] = r.labels
    guidance = [i for i in r.items if i.kind is EvidenceKind.GUIDANCE]
    if step is None:
        assert run.status == "labelled" and guidance
        assert _ladder_events(gw) == [] and _label_calls(gw) == 1
        return
    # Unlabelled, with the gateway's plain reason: never a silent skip, never a guessed label.
    assert (run.status, run.reason, run.labelled, run.cost_usd) == ("failed", "spend_ladder", 0, 0)
    assert guidance == []
    assert _ladder_events(gw) == [(step, PURPOSE, "press_release", f"{Q3}/adbeex991q326.htm")]
    assert _label_calls(gw) == 0  # nothing was sent
    # The filing and the release's headline, quoted verbatim, are still evidence.
    kinds = {(i.kind, i.accession) for i in r.items}
    assert {(EvidenceKind.FILING, Q3), (EvidenceKind.PRESS_RELEASE, Q3)} <= kinds


def test_a_review_reads_a_held_label_s_filing_as_unread(
    evidence_paths: Paths, tmp_path: Path
) -> None:
    """Through the review's evidence source: the hold is a note with its reason, and the filing
    stays unread, so the next review reads it again."""
    gw = replay_gateway(tmp_path)
    spend(gw.user_db, 48.0, at=NOW)
    source = SecEvidence(paths=evidence_paths, prices=price_book(), labeller=gw, sec=_no_gateway)
    found = source.items("ADBE", SINCE, run_id="review", work=Work.REVIEW_TRIGGERED)
    assert Q3 in found.incomplete
    assert any(Q3 in n and "spend_ladder" in n for n in found.notes)
    assert not [i for i in found.items if i.kind is EvidenceKind.GUIDANCE]


def test_a_person_s_glint_evidence_is_never_held_back(
    monkeypatch: pytest.MonkeyPatch,
    settings: Settings,
    evidence_paths: Paths,  # the bulk download and the 8-Ks, laid out in `settings.raw_dir`
    calendar: Calendar,
    tmp_path: Path,
) -> None:
    """At the essential step, where only work a person started runs, `glint evidence` labels."""
    gw = replay_gateway(tmp_path / "llm")
    spend(gw.user_db, 48.0, at=NOW)
    seen = _spy(gw)

    def fixed_calendar(_paths: Paths) -> Calendar:
        return calendar

    def the_replay(*_a: object, **_k: object) -> Gateway:
        return gw

    monkeypatch.setattr(ecli, "get_settings", lambda: settings)
    monkeypatch.setattr(ecli, "session_calendar", fixed_calendar)
    monkeypatch.setattr(ecli, "configure_logging", lambda: None)
    monkeypatch.setattr(ecli, "open_gateway", the_replay)
    result = CliRunner().invoke(app, ["evidence", "ADBE", "--since", SINCE.isoformat(), "--json"])
    assert result.exit_code == 0, result.output
    r = json.loads(result.output)
    assert [lr["status"] for lr in r["labels"]] == ["labelled"]
    assert any(i["kind"] == "guidance" for i in r["items"])
    assert seen == [Work.REQUESTED]
    assert _ladder_events(gw) == []
