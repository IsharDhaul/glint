"""`glint calls eval` (WT-30): classifier precision and recall on fictional calls. Costs money.

Two sets of fictional questions with true labels:

- **generator**: every Q&A pair in the corpus `glint calls synth` would write for the seed (built
  in memory from the same seed, so it is the same corpus), with the labels the generator planted;
- **hard**: the 30 hand-written cases in `evals/calls/hard_cases.yaml`, where the templates are
  easy and real calls aren't.

Each question goes to the fast model through the gateway (one run, so the per-run cap holds).
The scores are computed in code: per label, precision (of the questions the classifier gave that
label, the share that truly have it) and recall (of the questions that truly have it, the share
it found). A question the classifier couldn't label (no model, a quote that wasn't verbatim)
counts against recall and is listed. Every run writes its record, answers included, to
`evals/calls/runs/`; the decisions file (docs/decisions/WT-30.md) keeps one line per run with
its date and cost.

`suite` is the recording suite the replay tests use (`glint llm record
glint.calls.eval_cli:suite`): the hard cases plus one generated call.
"""

import json
import threading
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Any, Literal

import typer
import yaml
from pydantic import BaseModel, ConfigDict

from glint.calls import corpus as corpus_io
from glint.calls.classifier import (
    NOT_VERBATIM,
    SPAN_FEATURE,
    SavedClassification,
    Unclassified,
    classified_dir,
    classify_text,
    load_classification,
    load_classifier_prompt,
    save_classification,
    transcript_sha256,
)
from glint.calls.corpus import Corpus
from glint.calls.generator import generate
from glint.contracts.calls import EvidenceSpan, QuestionLabel
from glint.contracts.enums import AnswerLabel, ModelRole
from glint.core.log import configure_logging
from glint.core.paths import Paths
from glint.core.settings import get_settings
from glint.llm.client import Completion, Gateway
from glint.llm.config import GatewayConfig
from glint.llm.gateway import open_gateway
from glint.llm.prompts import Prompt
from glint.user.db import new_id

REPO = Path(__file__).resolve().parents[3]
HARD_CASES = REPO / "evals" / "calls" / "hard_cases.yaml"
RUNS_DIR = REPO / "evals" / "calls" / "runs"
DEFAULT_SEED = 7
SUITE_CALL = "fict-01-2026q3"
"""The one generated call (seed 7) the recording suite classifies beside the hard cases."""

LABELS: tuple[AnswerLabel, ...] = tuple(AnswerLabel)
ERROR_PREFIX = "error:"
"""Reason for a question whose classification raised (e.g. `error:APIStatusError`)."""
STOPPED_EXIT_CODE = 1
"""`glint calls eval` exit code when any question got no answer for a reason other than a quote
that wasn't verbatim (budget, model error, refusal, an exception): the record is written, but
the scores aren't a clean run."""


Source = Literal["generator", "hard"]


# --- the eval items -----------------------------------------------------------------------------


class HardCase(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str
    label: AnswerLabel
    why: str
    question: str
    answer: str


class HardCases(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    version: int
    fictional: Literal[True]
    invented_names: list[str]
    cases: list[HardCase]


def load_hard_cases(path: Path = HARD_CASES) -> HardCases:
    return HardCases.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))


@dataclass(frozen=True)
class Item:
    id: str  # call_id#question_order, or the hard case id
    source: Source
    question: str
    answer: str
    truth: AnswerLabel


def generator_items(corpus: Corpus, call_ids: Sequence[str] | None = None) -> list[Item]:
    """One item per question the generator labelled, in corpus order."""
    items: list[Item] = []
    for cid in call_ids if call_ids is not None else list(corpus.calls):
        call, labels = corpus.calls[cid], corpus.labels[cid]
        segs = {s.order: s for s in call.segments}
        for t in labels.questions:
            items.append(
                Item(
                    id=f"{cid}#{t.question_order}",
                    source="generator",
                    question=segs[t.question_order].text,
                    answer=segs[t.answer_order].text,
                    truth=t.label,
                )
            )
    return items


def hard_items(cases: HardCases) -> list[Item]:
    return [Item(c.id, "hard", c.question, c.answer, c.label) for c in cases.cases]


# --- running and scoring ------------------------------------------------------------------------


@dataclass(frozen=True)
class Prediction:
    id: str
    source: Source
    truth: AnswerLabel
    predicted: AnswerLabel | None
    quote: str | None  # the verbatim span, when there is a label
    span: tuple[int, int] | None  # its offsets in the answer
    reason: str | None  # why there is no label
    cost_usd: float
    calls: int
    cache_hits: int


def stopped(predictions: Sequence[Prediction]) -> list[Prediction]:
    """Questions with no label because the run was cut short, not because the model misquoted."""
    return [p for p in predictions if p.reason is not None and p.reason != NOT_VERBATIM]


def classify_items(
    gateway: Gateway,
    items: Sequence[Item],
    *,
    prompt: Prompt,
    run_id: str,
    workers: int = 1,
    on_done: Callable[[Prediction], None] | None = None,
) -> tuple[list[Prediction], list[Completion[Any]]]:
    completions: list[Completion[Any]] = []
    lock = threading.Lock()

    def one(item: Item) -> Prediction:
        try:
            answer, span, reason, done = classify_text(
                gateway, item.question, item.answer, prompt=prompt, run_id=run_id, ref_id=item.id
            )
        except Exception as exc:  # one failed question must not lose the run
            # The gateway has already metered whatever was sent (its llm_calls row keeps the
            # reserved estimate when the outcome is unknown); this question just has no label.
            answer, span, reason, done = None, None, f"{ERROR_PREFIX}{type(exc).__name__}", []
        with lock:
            completions.extend(done)
        p = Prediction(
            id=item.id,
            source=item.source,
            truth=item.truth,
            predicted=answer.label if answer is not None else None,
            quote=item.answer[span[0] : span[1]] if span is not None else None,
            span=span,
            reason=reason,
            cost_usd=sum(c.cost_usd for c in done),
            calls=len(done),
            cache_hits=sum(1 for c in done if c.cache_hit),
        )
        if on_done is not None:
            with lock:
                on_done(p)
        return p

    if workers <= 1:
        return [one(i) for i in items], completions
    with ThreadPoolExecutor(max_workers=workers) as pool:
        return list(pool.map(one, items)), completions


@dataclass(frozen=True)
class LabelScore:
    label: AnswerLabel
    support: int  # questions that truly have the label
    predicted: int  # questions the classifier gave the label
    correct: int
    precision: float | None  # None when nothing was predicted with the label
    recall: float | None  # None when no question truly has it


@dataclass(frozen=True)
class Score:
    n: int
    unclassified: int
    accuracy: float | None  # correct over all n (unclassified count as wrong)
    labels: list[LabelScore]
    confusion: dict[str, dict[str, int]] = field(default_factory=dict[str, dict[str, int]])
    """truth -> predicted (or "unclassified") -> count"""

    def by_label(self, label: AnswerLabel) -> LabelScore:
        return next(s for s in self.labels if s.label is label)


def score(predictions: Sequence[Prediction]) -> Score:
    """Precision and recall per label, from predictions. Pure."""
    cols = [lab.value for lab in LABELS] + ["unclassified"]
    confusion = {t.value: dict.fromkeys(cols, 0) for t in LABELS}
    for p in predictions:
        confusion[p.truth.value][p.predicted.value if p.predicted else "unclassified"] += 1
    scores: list[LabelScore] = []
    for lab in LABELS:
        support = sum(confusion[lab.value].values())
        predicted = sum(confusion[t.value][lab.value] for t in LABELS)
        correct = confusion[lab.value][lab.value]
        scores.append(
            LabelScore(
                label=lab,
                support=support,
                predicted=predicted,
                correct=correct,
                precision=correct / predicted if predicted else None,
                recall=correct / support if support else None,
            )
        )
    n = len(predictions)
    return Score(
        n=n,
        unclassified=sum(1 for p in predictions if p.predicted is None),
        accuracy=sum(s.correct for s in scores) / n if n else None,
        labels=scores,
        confusion=confusion,
    )


# --- labels saved for the stress read (step 2) -------------------------------------------------


def saved_labels(
    corpus: Corpus, predictions: Sequence[Prediction], *, model: str, prompt_version: str
) -> list[SavedClassification]:
    """One saved file per generated call whose every question was sent, in corpus order."""
    by_id = {p.id: p for p in predictions if p.source == "generator"}
    out: list[SavedClassification] = []
    for cid, call in corpus.calls.items():
        truths = corpus.labels[cid].questions
        preds = [by_id.get(f"{cid}#{t.question_order}") for t in truths]
        if not truths or any(p is None for p in preds):
            continue
        segs = {s.order: s for s in call.segments}
        labels: list[QuestionLabel] = []
        missing: list[Unclassified] = []
        for t, p in zip(truths, preds, strict=True):
            assert p is not None
            if p.predicted is None or p.span is None:
                missing.append(
                    Unclassified(
                        question_order=t.question_order,
                        answer_order=t.answer_order,
                        reason=p.reason or "no_answer",
                    )
                )
                continue
            start, end = p.span
            labels.append(
                QuestionLabel(
                    question_order=t.question_order,
                    answer_order=t.answer_order,
                    label=p.predicted,
                    span=EvidenceSpan(
                        segment_order=t.answer_order,
                        start=start,
                        end=end,
                        text=segs[t.answer_order].text[start:end],
                        feature=SPAN_FEATURE,
                    ),
                )
            )
        out.append(
            SavedClassification(
                call_id=cid,
                transcript_sha256=transcript_sha256(call),
                model=model,
                prompt_version=prompt_version,
                question_count=len(truths),
                questions=labels,
                unclassified=missing,
            )
        )
    return out


def save_labels(folder: Path, corpus: Corpus, files: Sequence[SavedClassification]) -> int:
    """Write each call's labels, except where that would replace complete labels for the same
    transcript with incomplete ones (a run cut short by the budget or an outage). Returns how
    many files were written."""
    written = 0
    for f in files:
        if f.unclassified:
            old = load_classification(folder, corpus.calls[f.call_id])
            if old is not None and not old.unclassified:
                continue
        save_classification(folder, f)
        written += 1
    return written


# --- the record of a run ------------------------------------------------------------------------


def run_record(
    *,
    started: datetime,
    model: str,
    prompt: Prompt,
    seed: int,
    generator_version: str,
    hard_cases_version: int,
    predictions: Sequence[Prediction],
    completions: Sequence[Completion[Any]],
) -> dict[str, Any]:
    sets: dict[str, Sequence[Prediction]] = {
        "generator": [p for p in predictions if p.source == "generator"],
        "hard": [p for p in predictions if p.source == "hard"],
        "all": predictions,
    }
    return {
        "fictional": True,
        "started": started.isoformat(timespec="seconds"),
        "model": model,
        "prompt": {"name": prompt.name, "version": prompt.version},
        "seed": seed,
        "generator_version": generator_version,
        "hard_cases_version": hard_cases_version,
        "cost_usd": round(sum(c.cost_usd for c in completions), 6),
        "model_calls": len(completions),
        "cache_hits": sum(1 for c in completions if c.cache_hit),
        "tokens": {
            "input": sum(c.usage.input_tokens for c in completions),
            "output": sum(c.usage.output_tokens for c in completions),
            "cache_read": sum(c.usage.cache_read_tokens for c in completions),
            "cache_write": sum(c.usage.cache_write_tokens for c in completions),
        },
        "scores": {k: _score_json(score(v)) for k, v in sets.items() if v},
        "predictions": [_prediction_json(p) for p in predictions],
    }


def _score_json(s: Score) -> dict[str, Any]:
    out = asdict(s)
    out["labels"] = [{**asdict(ls), "label": ls.label.value} for ls in s.labels]
    return out


def _prediction_json(p: Prediction) -> dict[str, Any]:
    out = asdict(p)
    out["truth"] = p.truth.value
    out["predicted"] = p.predicted.value if p.predicted else None
    return out


def write_record(record: dict[str, Any], folder: Path = RUNS_DIR) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    stamp = record["started"].replace(":", "").replace("-", "")[:15]
    version = record["prompt"]["version"].replace("+", "_")
    path = folder / f"{stamp}-call_classifier-{version}.json"
    n = 1
    while path.exists():  # two runs in the same second keep both records
        n += 1
        path = folder / f"{stamp}-call_classifier-{version}-{n}.json"
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(record, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.replace(path)
    return path


def _pct(v: float | None) -> str:
    return "—" if v is None else f"{v:.0%}"


def report_lines(record: dict[str, Any], *, misses: int = 10) -> list[str]:
    lines = [
        f"FICTIONAL · call classifier eval · {record['started']}",
        f"model {record['model']} · prompt {record['prompt']['name']} v"
        f"{record['prompt']['version']} · seed {record['seed']} "
        f"({record['generator_version']}) · hard cases v{record['hard_cases_version']}",
        f"cost ${record['cost_usd']:.4f} · {record['model_calls']} model calls, "
        f"{record['cache_hits']} from the cache",
        "",
    ]
    for name, s in record["scores"].items():
        lines.append(
            f"{name}: {s['n']} questions, accuracy {_pct(s['accuracy'])}, "
            f"unclassified {s['unclassified']}"
        )
        lines.append(f"  {'label':<16} {'precision':>9} {'recall':>7} {'support':>8} {'pred':>5}")
        for ls in s["labels"]:
            lines.append(
                f"  {ls['label']:<16} {_pct(ls['precision']):>9} {_pct(ls['recall']):>7} "
                f"{ls['support']:>8} {ls['predicted']:>5}"
            )
    wrong = [p for p in record["predictions"] if p["predicted"] != p["truth"]]
    if wrong:
        lines += ["", f"misses: {len(wrong)} (first {min(misses, len(wrong))})"]
        for p in wrong[:misses]:
            got = p["predicted"] or f"unclassified ({p['reason']})"
            lines.append(f"  {p['id']:<22} truth {p['truth']:<16} got {got}")
    return lines


# --- the CLI ------------------------------------------------------------------------------------

app = typer.Typer(
    help="Question-classifier precision and recall on fictional calls (costs money)",
    invoke_without_command=True,
)


@app.callback()
def eval_(
    *,
    seed: Annotated[
        int, typer.Option(help="Generator seed (the corpus `glint calls synth` makes)")
    ] = DEFAULT_SEED,
    only: Annotated[str | None, typer.Option(help="Only one set: generator or hard")] = None,
    limit: Annotated[
        int | None,
        typer.Option(min=1, help="At most this many generator calls (a cheaper check)"),
    ] = None,
    workers: Annotated[int, typer.Option(min=1, help="Questions sent at once")] = 4,
    yes: Annotated[bool, typer.Option("--yes", help="Don't ask before spending")] = False,
    out: Annotated[Path, typer.Option(help="Where the run's record goes")] = RUNS_DIR,
    save: Annotated[
        bool, typer.Option(help="Save each generated call's labels for the stress read")
    ] = True,
) -> None:
    """Classify every fictional question and print precision and recall per label."""
    configure_logging()
    if only not in (None, "generator", "hard"):
        typer.echo("glint calls eval: --only is generator or hard", err=True)
        raise typer.Exit(2)
    settings = get_settings()
    cfg = GatewayConfig.resolve(settings)
    if cfg.api_key is None:
        typer.echo("glint calls eval: needs ANTHROPIC_API_KEY (the eval calls the model)", err=True)
        raise typer.Exit(2)
    corpus = generate(seed)
    cases = load_hard_cases()
    call_ids = list(corpus.calls)[:limit] if limit is not None else None
    items: list[Item] = []
    if only in (None, "generator"):
        items += generator_items(corpus, call_ids)
    if only in (None, "hard"):
        items += hard_items(cases)
    if not yes:
        typer.confirm(
            f"Classify {len(items)} fictional questions with "
            f"{cfg.model_for(ModelRole.FAST)}? This calls the API and costs money "
            f"(at most ${cfg.run_budget_usd:.2f} for this run).",
            abort=True,
        )
    gateway = open_gateway(settings, cfg=cfg)
    prompt = load_classifier_prompt()
    started = datetime.now(UTC)
    count = [0]

    def progress(_: Prediction) -> None:
        count[0] += 1
        if count[0] % 50 == 0 or count[0] == len(items):
            typer.echo(f"  {count[0]}/{len(items)}", err=True)

    predictions, completions = classify_items(
        gateway,
        items,
        prompt=prompt,
        run_id=f"eval-calls-{new_id()[:8]}",
        workers=workers,
        on_done=progress,
    )
    used = {c.model for c in completions}
    record = run_record(
        started=started,
        model=", ".join(sorted(used)) or cfg.model_for(ModelRole.FAST),
        prompt=prompt,
        seed=seed,
        generator_version=corpus.manifest.generator_version,
        hard_cases_version=cases.version,
        predictions=predictions,
        completions=completions,
    )
    path = write_record(record, out)
    if save and only != "hard":
        folder = classified_dir(corpus_io.corpus_dir(Paths.from_settings(settings)))
        files = saved_labels(
            corpus, predictions, model=record["model"], prompt_version=prompt.version
        )
        written = save_labels(folder, corpus, files)
        typer.echo(
            f"saved labels for {written} of {len(files)} calls to {folder} (used by stress "
            f"reads of the seed-{seed} corpus; complete labels are never replaced by "
            "incomplete ones)",
            err=True,
        )
    for line in report_lines(record):
        typer.echo(line)
    cut = stopped(predictions)
    if cut:
        typer.echo(
            f"NOT A CLEAN RUN: {len(cut)} questions got no answer ({cut[0].reason}, first "
            "reason); they count against recall above."
        )
    typer.echo(f"record: {path}")
    typer.echo("Add a dated line with the cost to docs/decisions/WT-30.md.")
    if cut:
        raise typer.Exit(STOPPED_EXIT_CODE)


# --- the recording suite the replay tests use ---------------------------------------------------


def suite_items() -> list[Item]:
    return hard_items(load_hard_cases()) + generator_items(generate(DEFAULT_SEED), [SUITE_CALL])


def suite(gateway: Gateway, run_id: str) -> list[Completion[Any]]:
    """The calls the replay tests make: the hard cases and one generated call, one at a time."""
    _, completions = classify_items(
        gateway, suite_items(), prompt=load_classifier_prompt(), run_id=run_id
    )
    return completions
