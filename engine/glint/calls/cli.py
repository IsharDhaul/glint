"""`glint calls`: fictional transcripts and stress reads (WT-28); `eval` is WT-30's module.

Everything this command prints about a call says it is fictional (principle 13).
"""

import hashlib
from pathlib import Path

import duckdb
import typer

from glint.calls import corpus as corpus_io
from glint.calls import eval_cli
from glint.calls.classifier import classified_dir, load_classification
from glint.calls.features import DIFF_SUFFIX
from glint.calls.fiction import collisions
from glint.calls.generator import generate
from glint.calls.model import CallModelError, parse_call_id
from glint.calls.read import default_detector, save_read, stress_read
from glint.contracts.calls import Call, StressRead
from glint.contracts.enums import AnswerLabel, CallSection
from glint.core.log import configure_logging
from glint.core.paths import Paths
from glint.user.db import UserDatabase

app = typer.Typer(
    help="Fictional earnings calls, stress reads and the question-classifier eval",
    no_args_is_help=True,
)

FICTION_BANNER = "FICTIONAL: every company, person, firm and figure is invented (principle 13)."


def _real_companies(paths: Paths) -> tuple[str, list[tuple[str, list[str]]]] | None:
    """(build id, [(name, tickers)]) from the current build; None without a real one (a synthetic
    build's names are invented too, so checking against them proves nothing)."""
    from glint.api.build import read_pointer  # noqa: PLC0415 (api imports are heavy)

    pointer = read_pointer(paths)
    if pointer is None or pointer.synthetic:
        return None
    db = paths.db_dir / pointer.path
    if not db.exists():
        return None
    with duckdb.connect(str(db), read_only=True) as con:
        rows: list[tuple[str, list[str] | None]] = con.execute(
            "SELECT name, tickers FROM companies"
        ).fetchall()
    return pointer.build_id, [(str(n), [str(t) for t in ts or []]) for n, ts in rows]


def corpus_digest(files: list[Path], root: Path) -> str:
    h = hashlib.sha256()
    for f in sorted(files):
        h.update(str(f.relative_to(root)).encode() + b"\0" + f.read_bytes())
    return h.hexdigest()


@app.command()
def synth(
    seed: int = typer.Option(7, help="Random seed (same seed, same bytes)."),
    out: Path | None = typer.Option(
        None, help="Folder to write; default ~/GlintData/raw/calls/fictional (GLINT_RAW_DIR)."
    ),
) -> None:
    """Generate the fictional corpus: 12 companies × 8 quarterly calls, with true labels."""
    configure_logging()
    paths = Paths.from_settings()
    real = _real_companies(paths)
    if real is not None:
        build_id, companies = real
        found = collisions(companies)
        if found:
            for f in found:
                typer.echo(f"name clash: {f}", err=True)
            typer.echo("refusing to write: a fictional name touches a real company", err=True)
            raise typer.Exit(1)
        typer.echo(f"checked the cast against {len(companies):,} companies in build {build_id}")
    else:
        typer.echo(
            "no real build current: name check against a build skipped "
            "(the tests check SEC's full list)"
        )
    corpus = generate(seed)
    target = out or corpus_io.corpus_dir(paths)
    files = corpus_io.write(corpus, target)
    m = corpus.manifest
    typer.echo(FICTION_BANNER)
    typer.echo(
        f"wrote {len(m.calls)} calls ({len(m.companies)} companies × {len(m.quarters)} quarters, "
        f"{m.quarters[0]}–{m.quarters[-1]}, seed {seed}) to {target}"
    )
    for c in m.companies:
        stressed = f"stressed {c.stress_quarter}" if c.stress_quarter else "control (no stress)"
        typer.echo(f"  {c.id}  {c.name:<24} {c.industry:<20} {stressed}")
    typer.echo(f"sha256 {corpus_digest(files, target)}  ({m.generator_version})")


NOT_REAL = (
    "Glint has no transcript source for real companies yet; only fictional calls exist "
    "(ids like fict-03-2026q3)."
)


def _fmt_rate(v: float | None) -> str:
    return "—" if v is None else f"{v:+.1f}" if v < 0 else f"{v:.1f}"


def _fmt_pct(v: float | None) -> str:
    return "—" if v is None else f"{v:.2f}"


def _print_read(call: Call, read: StressRead, evidence_per_feature: int) -> None:
    typer.echo(
        f"FICTIONAL · {call.company_name} ({call.company_id}) · {call.quarter} call, "
        f"{call.call_date.isoformat()}"
    )
    typer.echo("A reading aid, not a signal: agents never see it (agent_visible: false).")
    typer.echo(f"detector {read.detector_version} · history: {read.history_calls} earlier calls")
    typer.echo("")
    typer.echo(
        "Rates per 1,000 management words; pct = percentile against this company's "
        "earlier calls (0–1)."
    )
    typer.echo(
        f"{'feature':<12} {'prepared':>9} {'pct':>5} {'q&a':>9} {'pct':>5} "
        f"{'q&a−prep':>9} {'pct':>5}"
    )
    by = {(f.name, f.section): f for f in read.features}
    names = [f.name for f in read.features if f.section is CallSection.PREPARED]
    notes: dict[str, str] = {}
    for name in names:
        cells: list[str] = []
        for key in (
            (name, CallSection.PREPARED),
            (name, CallSection.QA),
            (name + DIFF_SUFFIX, None),
        ):
            f = by[key]
            cells += [f"{_fmt_rate(f.rate_per_1000):>9}", f"{_fmt_pct(f.percentile):>5}"]
            if f.note is not None:
                notes[f.note.message] = f.note.code
        typer.echo(f"{name:<12} " + " ".join(cells))
    for message, code in notes.items():
        typer.echo(f"— {code}: {message}")
    if read.non_answer_rate is not None:
        deflected = sum(1 for q in read.questions if q.label is AnswerLabel.DEFLECTED)
        typer.echo(
            f"non-answer rate: {read.non_answer_rate:.2f} ({deflected} of {len(read.questions)}"
            " questions deflected; question classifier, fast model)"
        )
    elif read.questions:
        typer.echo(
            f"non-answer rate: — ({len(read.questions)} questions labelled; the rest weren't, "
            "so no rate)"
        )
    else:
        typer.echo(
            "non-answer rate: — (no question labels for this transcript yet: "
            "`glint calls eval` makes them)"
        )
    for q in read.questions:
        typer.echo(f"  Q #{q.question_order:<3} {q.label.value:<16} “{q.span.text}”")
    typer.echo("")
    typer.echo(f"evidence: {len(read.evidence)} spans; first {evidence_per_feature} per feature")
    seg = {s.order: s for s in call.segments}
    shown: dict[str, int] = {}
    for e in read.evidence:
        if shown.get(e.feature, 0) >= evidence_per_feature:
            continue
        shown[e.feature] = shown.get(e.feature, 0) + 1
        s = seg[e.segment_order]
        lo, hi = max(0, e.start - 50), min(len(s.text), e.end + 50)
        context = s.text[lo : e.start] + "[" + e.text + "]" + s.text[e.end : hi]
        typer.echo(f"  {e.feature:<11} #{e.segment_order:<3} {s.speaker}: …{context}…")


@app.command()
def read(
    call_id: str = typer.Argument(..., help="A fictional call id, e.g. fict-03-2026q3."),
    folder: Path | None = typer.Option(None, "--from", help="Corpus folder (default: raw dir)."),
    save: bool = typer.Option(True, help="Store the read in user.sqlite (stress_reads)."),
    evidence: int = typer.Option(3, help="Evidence spans to print per feature."),
) -> None:
    """Stress read for one fictional call: features, percentiles, evidence."""
    configure_logging()
    try:
        parse_call_id(call_id)
    except CallModelError:
        typer.echo(f"{call_id}: not a fictional call id. {NOT_REAL}", err=True)
        raise typer.Exit(1) from None
    paths = Paths.from_settings()
    try:
        corpus = corpus_io.load(folder or corpus_io.corpus_dir(paths))
    except corpus_io.CorpusMissingError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(1) from None
    call = corpus.calls.get(call_id)
    if call is None:
        typer.echo(f"{call_id}: no such fictional call (see `glint calls synth` output)", err=True)
        raise typer.Exit(1)
    source = folder or corpus_io.corpus_dir(paths)
    classified = load_classification(classified_dir(source), call)
    result = stress_read(
        call, corpus.company_calls(call.company_id), default_detector(), classified
    )
    _print_read(call, result, evidence)
    if save:
        db = UserDatabase(paths.user_db)
        owner = db.ensure()
        con = db.connect()
        try:
            rid = save_read(con, owner.id, result)
        finally:
            con.close()
        typer.echo(f"saved stress read {rid} to {paths.user_db}")


app.add_typer(eval_cli.app, name="eval")
