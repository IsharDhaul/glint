"""`glint evidence eval`: the hand-labelled truth, scoring, and a run over replayed labels (step 5)."""

import json
from pathlib import Path

import pytest
import yaml
from typer.testing import CliRunner

import glint.evidence.eval_cli as ev
from glint.cli import app
from glint.evidence.config import load_config
from glint.evidence.eval_cli import (
    CASES,
    NONE,
    CaseResult,
    align,
    load_cases,
    read_release,
    score,
    scored_pairs,
)
from glint.filingtext.fetch import FetchedFiling
from tests.evidence.conftest import replay_gateway, unpack_text_fixtures

runner = CliRunner()
CFG = load_config()


def test_eval_is_a_command_not_a_ticker(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[tuple[int | None, bool]] = []

    def fake(limit: int | None, *, yes: bool = False, out: Path = ev.RUNS) -> None:
        seen.append((limit, yes))

    monkeypatch.setattr(ev, "run_eval_command", fake)
    result = runner.invoke(app, ["evidence", "eval", "--limit", "2", "--yes"])
    assert result.exit_code == 0, result.output
    assert seen == [(2, True)]


# --- the eval ----------------------------------------------------------------------------------


def test_cases_file_is_20_releases_with_both_lists() -> None:
    cases = load_cases()
    assert len(cases) == 20 and len({c.accession for c in cases}) == 20
    labels = {g.label for c in cases for g in c.guidance}
    assert {lab.value for lab in labels if lab} == {"raised", "lowered", "reaffirmed", "issued"}
    raw = yaml.safe_load(CASES.read_text())
    assert raw["version"] == 1


def test_scoring_per_label_and_detection() -> None:
    pairs = [
        ("raised", "raised"),
        ("raised", "issued"),
        ("issued", "issued"),
        (NONE, "issued"),
        ("lowered", NONE),
        (NONE, NONE),
    ]
    per, det = score(pairs)
    s = {x.label: x for x in per}
    assert (s["raised"].tp, s["raised"].fp, s["raised"].fn) == (1, 0, 1)
    assert (s["issued"].tp, s["issued"].fp, s["issued"].fn) == (1, 2, 0)
    assert s["lowered"].recall == 0.0 and s["lowered"].precision is None
    assert s["withdrawn"].precision is None and s["withdrawn"].recall is None
    assert (det.tp, det.fp, det.fn) == (3, 1, 1)


@pytest.fixture(scope="module")
def adbe_q3(tmp_path_factory: pytest.TempPathFactory) -> FetchedFiling:
    raw = tmp_path_factory.mktemp("raw")
    return FetchedFiling.from_folder(
        unpack_text_fixtures(raw, ("ADBE-8-K-2026-09",))["ADBE-8-K-2026-09"]
    )


def test_truth_lines_up_with_todays_units_or_fails_loudly(adbe_q3: FetchedFiling) -> None:
    case = next(c for c in load_cases() if c.accession == "0000796343-26-000147")
    release = read_release(adbe_q3, CFG)
    assert release is not None
    truth, err = align(case, release)
    assert err is None
    assert sum(1 for t in truth.values() if t != NONE) == len(case.guidance)
    assert len(truth) == len(release.units) - len(case.ambiguous)
    shifted = case.model_copy(
        update={
            "guidance": [case.guidance[0].model_copy(update={"start": case.guidance[0].start + 1})]
        }
    )
    assert align(shifted, release)[1] is not None


def test_eval_over_replayed_labels(tmp_path: Path) -> None:
    """ADBE Q3 and LOW are in both the eval cases and the recording suite: the eval replays the
    same calls the command makes, and every scored unit lines up."""
    cases = [c for c in load_cases() if c.ticker in ("ADBE", "LOW")]
    raw = tmp_path / "raw"
    folders = unpack_text_fixtures(raw, ("ADBE-8-K-2026-09", "LOW-8-K"))
    fetched = {
        FetchedFiling.from_folder(f).filing.accession: FetchedFiling.from_folder(f)
        for f in folders.values()
    }
    results, completions = ev.evaluate(replay_gateway(tmp_path), cases, fetched, CFG)
    assert [r.error for r in results] == [None, None]
    assert len(completions) == 2
    pairs = scored_pairs(results)
    assert len(pairs) == sum(len(r.truth) for r in results)
    record = ev.run_record(results, completions)
    path = ev.write_record(record, tmp_path / "runs")
    saved = json.loads(path.read_text())
    assert saved["releases"] == 2 and saved["detection"]["tp"] > 0
    assert saved["model"] == "claude-haiku-5-5"


def test_unscored_release_is_reported() -> None:
    case = load_cases()[0]
    r = CaseResult(case, error="model gave no answer: budget")
    assert scored_pairs([r]) == []
