"""`glint calls`: fictional transcripts and stress reads (WT-28); `eval` lives in WT-30's module.

Everything this command prints about a call says it is fictional (principle 13).
"""

import hashlib
from pathlib import Path

import duckdb
import typer

from glint.calls import corpus as corpus_io
from glint.calls import eval_cli
from glint.calls.fiction import collisions
from glint.calls.generator import generate
from glint.core.cli_stub import stub_command
from glint.core.log import configure_logging
from glint.core.paths import Paths

app = typer.Typer(
    help="Fictional earnings calls and stress reads (eval planned: WT-30)",
    no_args_is_help=True,
)

FICTION_BANNER = "FICTIONAL: every company, person, firm and figure is invented (principle 13)."


def _real_companies(paths: Paths) -> tuple[str, list[tuple[str, list[str]]]] | None:
    """(build id, [(name, tickers)]) from the current build, or None without one."""
    from glint.api.build import read_pointer  # noqa: PLC0415 (api imports are heavy)

    pointer = read_pointer(paths)
    if pointer is None:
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
        typer.echo("no current build: name check against a build skipped (the tests still run it)")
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


stub_command(app, "read", "WT-28", "Stress read for one call, e.g. fict-03-2026q3")
app.add_typer(eval_cli.app, name="eval")
