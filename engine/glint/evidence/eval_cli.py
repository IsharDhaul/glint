"""`glint evidence eval`: label 20 hand-labelled press releases and score the labels (WT-65 step 5).

The truth is `evals/evidence/cases.yaml`: for each release, the guidance units with their true
label and the ambiguous units left out of the score; every other unit is not guidance. Each
truth unit is stored by offset and verbatim text, and the eval checks both against the units it
cuts today, so a change to the unit rules fails the run instead of scoring the wrong sentence.

Scoring is per unit. A unit's prediction is the label of the model's first verbatim quote inside
it, or "not guidance" when the model quoted nothing there (a quote that wasn't verbatim was
dropped and counts as nothing). For each label: precision over the units the model gave that label,
recall over the units that truly have it. Detection scores guidance against not guidance,
whatever the direction. Ambiguous units count for neither.

Documents come from the raw text cache (fetched once through `core/http.py`); the model calls go
through the gateway (answer cache, budget, metering). Each run writes
`evals/evidence/runs/<time>-<prompt version>.json`.
"""

import asyncio
import os
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import orjson
import typer
import yaml
from pydantic import BaseModel, ConfigDict

from glint.core.http import SecGateway
from glint.core.log import configure_logging
from glint.core.paths import Paths
from glint.core.settings import REPO_ROOT, get_settings
from glint.evidence.config import EvidenceConfig, load_config
from glint.evidence.fetch import (
    PressRelease,
    cached_current_report,
    fetch_current_report,
    press_release,
)
from glint.evidence.guidance import Labelling, load_guidance_prompt
from glint.evidence.models import GuidanceLabel
from glint.evidence.release import Unit
from glint.evidence.service import label_press_release
from glint.filingtext.blocks import DocText
from glint.filingtext.fetch import FetchedFiling
from glint.filingtext.locate import FilingRef
from glint.llm.client import Completion, Gateway
from glint.llm.gateway import open_gateway
from glint.user.db import UserDatabase

CASES = REPO_ROOT / "evals" / "evidence" / "cases.yaml"
RUNS = REPO_ROOT / "evals" / "evidence" / "runs"
NOT_CLEAN_EXIT_CODE = 3
NONE = "none"  # the truth or prediction for a unit that isn't guidance


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class TruthUnit(_Model):
    start: int
    text: str
    label: GuidanceLabel | None = None  # None under `ambiguous`


class ReleaseCase(_Model):
    ticker: str
    cik: str
    accession: str
    form: str
    filing_date: date
    primary_document: str
    document: str
    company: str
    guidance: list[TruthUnit]
    ambiguous: list[TruthUnit]

    def ref(self) -> FilingRef:
        return FilingRef(
            self.cik, self.accession, self.form, self.filing_date, None, self.primary_document
        )


def load_cases(path: Path = CASES) -> list[ReleaseCase]:
    data: dict[str, Any] = yaml.safe_load(path.read_text(encoding="utf-8"))
    return [ReleaseCase.model_validate(r) for r in data["releases"]]


# --- one release ---------------------------------------------------------------------------------


@dataclass(frozen=True)
class Release:
    source: PressRelease
    doc: DocText
    units: list[Unit]
    document: str


def read_release(fetched: FetchedFiling, cfg: EvidenceConfig) -> Release | None:
    """The press release of a fetched 8-K, as `glint evidence` picks and cuts it; None when no
    exhibit reads as one."""
    pr = press_release(fetched, cfg)
    if pr.doc is None or pr.choice.document is None:
        return None
    return Release(pr, pr.doc, pr.units(cfg), pr.choice.document.name)


@dataclass
class CaseResult:
    case: ReleaseCase
    error: str | None = None  # why the release couldn't be scored
    truth: dict[int, str] = field(default_factory=dict[int, str])  # unit start → label or none
    predicted: dict[int, str] = field(default_factory=dict[int, str])
    unit_text: dict[int, str] = field(default_factory=dict[int, str])
    labelling: Labelling | None = None


def align(case: ReleaseCase, release: Release) -> tuple[dict[int, str], str | None]:
    """Truth per unit start (ambiguous units left out), or the reason the truth doesn't line up."""
    if release.document != case.document:
        return {}, f"press release is {release.document}, the truth was made on {case.document}"
    by_start = {u.start: u for u in release.units}
    text = release.doc.text
    truth = {u.start: NONE for u in release.units}
    for t in [*case.guidance, *case.ambiguous]:
        u = by_start.get(t.start)
        if u is None or text[u.start : u.end] != t.text:
            return {}, f"truth unit at {t.start} no longer lines up: {t.text[:60]!r}"
        if t.label is None:
            truth.pop(t.start, None)
        else:
            truth[t.start] = t.label.value
    return truth, None


def predictions(release: Release, labelling: Labelling) -> dict[int, str]:
    """A unit's prediction: the label of the first verbatim quote inside it, else none."""
    out = {u.start: NONE for u in release.units}
    seen: set[int] = set()
    for s in labelling.spans:
        if s.unit.start not in seen:
            out[s.unit.start] = s.label.value
            seen.add(s.unit.start)
    return out


# --- scoring --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Score:
    label: str
    tp: int
    fp: int
    fn: int

    @property
    def precision(self) -> float | None:
        return self.tp / (self.tp + self.fp) if self.tp + self.fp else None

    @property
    def recall(self) -> float | None:
        return self.tp / (self.tp + self.fn) if self.tp + self.fn else None


def score(pairs: Sequence[tuple[str, str]]) -> tuple[list[Score], Score]:
    """(per-label scores, detection score) over (truth, predicted) pairs."""
    per: list[Score] = []
    for lab in (g.value for g in GuidanceLabel):
        tp = sum(1 for t, p in pairs if t == lab and p == lab)
        fp = sum(1 for t, p in pairs if t != lab and p == lab)
        fn = sum(1 for t, p in pairs if t == lab and p != lab)
        per.append(Score(lab, tp, fp, fn))
    det = Score(
        "guidance",
        tp=sum(1 for t, p in pairs if NONE not in (t, p)),
        fp=sum(1 for t, p in pairs if t == NONE != p),
        fn=sum(1 for t, p in pairs if t != NONE and p == NONE),
    )
    return per, det


def scored_pairs(results: Sequence[CaseResult]) -> list[tuple[str, str]]:
    return [
        (t, r.predicted.get(start, NONE))
        for r in results
        if r.error is None
        for start, t in r.truth.items()
    ]


# --- the run -----------------------------------------------------------------------------------


def evaluate(
    gateway: Gateway,
    cases: Sequence[ReleaseCase],
    fetched: dict[str, FetchedFiling],
    cfg: EvidenceConfig,
    *,
    run_id: str | None = None,
) -> tuple[list[CaseResult], list[Completion[Any]]]:
    """Label every release and line its predictions up with the truth. No network but the
    gateway's."""
    prompt = load_guidance_prompt()
    results: list[CaseResult] = []
    done: list[Completion[Any]] = []
    for case in cases:
        r = CaseResult(case)
        results.append(r)
        release = read_release(fetched[case.accession], cfg)
        if release is None:
            r.error = "no exhibit reads as a press release"
            continue
        truth, err = align(case, release)
        if err is not None:
            r.error = err
            continue
        r.truth = truth
        r.unit_text = {u.start: release.doc.text[u.start : u.end] for u in release.units}
        lab, completion = label_press_release(
            gateway,
            release.source,
            company=case.company,
            form=case.form,
            accession=case.accession,
            cfg=cfg,
            prompt=prompt,
            run_id=run_id,
        )
        done.append(completion)
        r.labelling = lab
        if not lab.ok:
            r.error = f"model gave no answer: {lab.reason}"
            continue
        r.predicted = predictions(release, lab)
    return results, done


async def fetch_cases(paths: Paths, cases: Sequence[ReleaseCase]) -> dict[str, FetchedFiling]:
    """Every case's 8-K from the cache, fetching (through `core/http.py`) only what's missing."""
    out: dict[str, FetchedFiling] = {}
    missing: list[ReleaseCase] = []
    for c in cases:
        f = cached_current_report(paths.raw_dir, c.ref())
        if f is None:
            missing.append(c)
        else:
            out[c.accession] = f
    if missing:
        async with SecGateway() as gw:
            for c in missing:
                out[c.accession] = await fetch_current_report(gw, paths.raw_dir, c.ref())
    return out


def _pct(v: float | None) -> str:
    return "—" if v is None else f"{v:.0%}"


def run_record(
    results: Sequence[CaseResult], completions: Sequence[Completion[Any]]
) -> dict[str, Any]:
    pairs = scored_pairs(results)
    per, det = score(pairs)
    first = completions[0] if completions else None
    return {
        "prompt_version": first.prompt_version if first else None,
        "model": first.model if first else None,
        "cases": str(CASES.relative_to(REPO_ROOT)),
        "releases": len(results),
        "scored_units": len(pairs),
        "cost_usd": round(sum(c.cost_usd for c in completions), 6),
        "model_calls": len(completions),
        "cache_hits": sum(1 for c in completions if c.cache_hit),
        "detection": _score_json(det),
        "labels": [_score_json(s) for s in per],
        "releases_detail": [
            {
                "ticker": r.case.ticker,
                "accession": r.case.accession,
                "error": r.error,
                "dropped": r.labelling.dropped if r.labelling else [],
                "misses": [
                    {
                        "start": s,
                        "truth": t,
                        "predicted": r.predicted.get(s, NONE),
                        "text": r.unit_text.get(s, ""),
                    }
                    for s, t in sorted(r.truth.items())
                    if r.predicted.get(s, NONE) != t
                ],
            }
            for r in results
        ],
    }


def _score_json(s: Score) -> dict[str, Any]:
    return {
        "label": s.label,
        "tp": s.tp,
        "fp": s.fp,
        "fn": s.fn,
        "precision": s.precision,
        "recall": s.recall,
    }


def write_record(record: dict[str, Any], folder: Path = RUNS) -> Path:
    """Atomically, never over a record from the same second."""
    folder.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S")
    version = str(record.get("prompt_version") or "none").replace("+", "_")
    path = folder / f"{stamp}-evidence_guidance-{version}.json"
    n = 1
    while path.exists():
        path = folder / f"{stamp}-{n}-evidence_guidance-{version}.json"
        n += 1
    fd, tmp = tempfile.mkstemp(dir=folder, suffix=".part")
    with os.fdopen(fd, "wb") as fh:
        fh.write(orjson.dumps(record, option=orjson.OPT_INDENT_2) + b"\n")
    Path(tmp).replace(path)
    return path


def run_eval_command(limit: int | None, *, yes: bool = False, out: Path = RUNS) -> None:
    configure_logging()
    settings = get_settings()
    paths = Paths.from_settings(settings)
    cfg = load_config()
    cases = load_cases()[:limit] if limit else load_cases()
    if not yes:
        typer.confirm(
            f"Label {len(cases)} press releases with the fast model? This costs money (about"
            " $0.002 a release; $0 for answers already in the cache).",
            abort=True,
        )
    fetched = asyncio.run(fetch_cases(paths, cases))
    gateway = open_gateway(settings, user_db=UserDatabase(paths.user_db))
    if gateway.transport is None:
        typer.echo("error: no model (no ANTHROPIC_API_KEY): the eval needs one", err=True)
        raise typer.Exit(2)
    run_id = f"evidence-eval-{datetime.now(UTC).strftime('%Y%m%dT%H%M%S')}"
    results, completions = evaluate(gateway, cases, fetched, cfg, run_id=run_id)
    record = run_record(results, completions)
    path = write_record(record, out)
    typer.echo(
        f"{record['releases']} releases, {record['scored_units']} scored units;"
        f" model {record['model']}, prompt {record['prompt_version']};"
        f" {record['model_calls']} calls ({record['cache_hits']} cached),"
        f" ${record['cost_usd']:.4f}"
    )
    d = record["detection"]
    typer.echo(
        f"  guidance vs not   precision {_pct(d['precision'])}  recall {_pct(d['recall'])}"
        f"  (tp {d['tp']}, fp {d['fp']}, fn {d['fn']})"
    )
    for s in record["labels"]:
        typer.echo(
            f"  {s['label']:<16}  precision {_pct(s['precision'])}  recall"
            f" {_pct(s['recall'])}  (tp {s['tp']}, fp {s['fp']}, fn {s['fn']})"
        )
    dropped = sum(len(r["dropped"]) for r in record["releases_detail"])
    typer.echo(f"  quotes dropped (not verbatim in their unit): {dropped}")
    errors = [r for r in record["releases_detail"] if r["error"]]
    for r in errors:
        typer.echo(f"  {r['ticker']} {r['accession']}: {r['error']}")
    typer.echo(f"record: {path}")
    typer.echo("Add a dated line with the results and cost to docs/decisions/WT-65.md.")
    if errors:
        typer.echo(f"NOT A CLEAN RUN: {len(errors)} releases weren't scored.")
        raise typer.Exit(NOT_CLEAN_EXIT_CODE)
