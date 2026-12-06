"""`glint calls eval` (WT-30 step 3): the hard cases, scoring, saved labels, and the classifier on
recorded answers (`glint llm record glint.calls.eval_cli:suite`), replayed, never the network."""

import gzip
import json
import re
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

import pytest
from typer.testing import CliRunner

import glint.calls.eval_cli as ev
from glint.calls.classifier import load_classification, save_classification
from glint.calls.corpus import Corpus
from glint.calls.model import qa_pairs
from glint.cli import app
from glint.contracts.enums import AnswerLabel, LlmMode
from glint.core.settings import Settings
from glint.llm.client import Gateway
from glint.llm.config import GatewayConfig
from glint.llm.gateway import recordings_dir
from glint.llm.transport import ReplayTransport
from glint.user.db import UserDatabase
from tests.conftest import make_settings

runner = CliRunner()
FIXTURES = Path(__file__).parent.parent / "fixtures" / "calls"
SUITE = "calls_eval_cli_suite"  # where `glint llm record glint.calls.eval_cli:suite` writes
NOW = datetime(2026, 12, 5, 12, 0, tzinfo=UTC)
A, P, D = AnswerLabel.ANSWERED, AnswerLabel.PARTLY_ANSWERED, AnswerLabel.DEFLECTED


@pytest.fixture(autouse=True)
def _no_logging_setup(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ev, "configure_logging", lambda: None)


# --- the hard cases -----------------------------------------------------------------------------


def test_thirty_hard_cases_ten_of_each_label_with_unique_ids() -> None:
    cases = ev.load_hard_cases()
    assert cases.fictional is True and len(cases.cases) == 30
    assert len({c.id for c in cases.cases}) == 30
    for label in AnswerLabel:
        assert sum(1 for c in cases.cases if c.label is label) == 10


def _sec_words_and_tickers() -> tuple[set[str], set[str]]:
    data = json.loads(gzip.decompress((FIXTURES / "sec_company_names.json.gz").read_bytes()))
    words: set[str] = set()
    tickers: set[str] = set()
    for name, ticker in data["data"]:
        words |= set(re.findall(r"[A-Za-z]+", name.upper()))
        if ticker:
            tickers.add(ticker.upper())
    return words, tickers


# Capitalised words the hard cases may use mid-sentence that aren't invented names.
ORDINARY_CAPITALS = {"I", "America", "January", "February", "March", "May", "October", "M&A",
                     "Rotterdam"}  # fmt: skip


def test_hard_cases_name_no_real_company(tmp_path: Path) -> None:
    """Principle 13: every invented name is checked against SEC's company list (names and
    tickers), and no other proper noun slips in unlisted."""
    cases = ev.load_hard_cases()
    words, tickers = _sec_words_and_tickers()
    invented = {w for n in cases.invented_names for w in n.split()}
    for w in invented - {"Mark", "II"}:  # "Mark II" is a product generation, not a name
        assert w.upper() not in words, f"{w} is a word of a real company name"
        assert w.upper() not in tickers, f"{w} is a real ticker"
    for c in cases.cases:
        for text in (c.question, c.answer):
            for m in re.finditer(r"(?<![.!?:]\s)(?<!^)\b([A-Z][A-Za-z&]*)", text):
                assert m.group(1) in invented | ORDINARY_CAPITALS, (c.id, m.group(1))


# --- scoring ------------------------------------------------------------------------------------


def _p(i: int, truth: AnswerLabel, got: AnswerLabel | None) -> ev.Prediction:
    return ev.Prediction(
        id=f"x-{i}", source="hard", truth=truth, predicted=got, quote=None, span=None,
        reason=None if got else "quote_not_verbatim", cost_usd=0.0, calls=1, cache_hits=0,
    )  # fmt: skip


def test_precision_and_recall_per_label() -> None:
    preds = [
        _p(0, D, D), _p(1, D, D), _p(2, D, P), _p(3, D, None),  # 4 deflected: 2 found
        _p(4, A, D), _p(5, A, A), _p(6, A, A),                   # one answered called deflected
        _p(7, P, P), _p(8, P, A),
    ]  # fmt: skip
    s = ev.score(preds)
    d = s.by_label(D)
    assert (d.support, d.predicted, d.correct) == (4, 3, 2)
    assert d.precision == pytest.approx(2 / 3) and d.recall == pytest.approx(0.5)
    a = s.by_label(A)
    assert a.precision == pytest.approx(2 / 3) and a.recall == pytest.approx(2 / 3)
    p = s.by_label(P)
    assert p.precision == pytest.approx(0.5) and p.recall == pytest.approx(0.5)
    assert s.unclassified == 1 and s.n == 9 and s.accuracy == pytest.approx(5 / 9)
    assert s.confusion["deflected"]["unclassified"] == 1


def test_a_label_never_predicted_has_no_precision() -> None:
    s = ev.score([_p(0, A, A)])
    assert s.by_label(D).precision is None and s.by_label(D).recall is None


def test_generator_items_are_every_planted_question(corpus: Corpus) -> None:
    items = ev.generator_items(corpus)
    assert len(items) == sum(len(lab.questions) for lab in corpus.labels.values())
    assert len({i.id for i in items}) == len(items)
    first = corpus.calls["fict-01-2024q4"]
    pair = qa_pairs(first)[0]
    item = next(i for i in items if i.id == f"fict-01-2024q4#{pair.question.order}")
    assert (item.question, item.answer) == (pair.question.text, pair.answer.text)


# --- the recorded answers, replayed -------------------------------------------------------------


def replay_gateway(tmp_path: Path) -> Gateway:
    s = make_settings(
        db_dir=tmp_path / "data",
        raw_dir=tmp_path / "raw",
        llm_cache_dir=tmp_path / "llm-cache",
        llm_mode=LlmMode.REPLAY.value,
    )
    db = UserDatabase(tmp_path / "data" / "user.sqlite")
    db.ensure()
    cfg = replace(GatewayConfig.resolve(s), api_key=None)
    return Gateway(cfg, ReplayTransport(recordings_dir(SUITE)), db, clock=lambda: NOW)


@pytest.fixture(scope="module")
def replayed(tmp_path_factory: pytest.TempPathFactory) -> list[ev.Prediction]:
    gw = replay_gateway(tmp_path_factory.mktemp("eval"))
    preds, _ = ev.classify_items(
        gw, ev.suite_items(), prompt=ev.load_classifier_prompt(), run_id="test"
    )
    return preds


def test_every_recorded_label_has_a_verbatim_span(replayed: list[ev.Prediction]) -> None:
    items = {i.id: i for i in ev.suite_items()}
    assert len(replayed) == len(items)
    assert [p.id for p in replayed if p.predicted is None] == []  # every recording grounded
    for p in replayed:
        assert p.span is not None and p.quote
        assert items[p.id].answer[p.span[0] : p.span[1]] == p.quote


def test_recorded_answers_score_and_save(
    replayed: list[ev.Prediction], corpus: Corpus, tmp_path: Path
) -> None:
    s = ev.score(replayed)
    assert s.n == len(replayed)
    files = ev.saved_labels(corpus, replayed, model="claude-haiku-5-5", prompt_version="v")
    assert [f.call_id for f in files] == [ev.SUITE_CALL]
    call = corpus.calls[ev.SUITE_CALL]
    save_classification(tmp_path, files[0])
    loaded = load_classification(tmp_path, call)
    assert loaded is not None and loaded.question_count == len(qa_pairs(call))
    for q in loaded.questions:
        assert call.segments[q.span.segment_order].text[q.span.start : q.span.end] == q.span.text


def test_run_record_and_report(replayed: list[ev.Prediction], tmp_path: Path) -> None:
    record = ev.run_record(
        started=NOW,
        model="claude-haiku-5-5",
        prompt=ev.load_classifier_prompt(),
        seed=7,
        generator_version="g",
        hard_cases_version=1,
        predictions=replayed,
        completions=[],
    )
    assert record["fictional"] is True and set(record["scores"]) == {"generator", "hard", "all"}
    path = ev.write_record(record, tmp_path)
    assert json.loads(path.read_text())["prompt"]["name"] == "call_classifier"
    text = "\n".join(ev.report_lines(record))
    assert "FICTIONAL" in text and "deflected" in text


# --- the CLI ------------------------------------------------------------------------------------


def test_eval_without_a_key_says_so_and_spends_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # make_settings ignores the environment and .env, so no key can leak in
    s = make_settings(db_dir=tmp_path / "data", raw_dir=tmp_path / "raw")
    monkeypatch.setattr(ev, "get_settings", lambda: s)
    result = runner.invoke(app, ["calls", "eval", "--yes"])
    assert result.exit_code == 2
    assert "needs ANTHROPIC_API_KEY" in result.output


# --- review fixes: saved labels, failures, the CLI over replay ----------------------------------


def test_an_incomplete_run_never_replaces_complete_labels(
    replayed: list[ev.Prediction], corpus: Corpus, tmp_path: Path
) -> None:
    good = ev.saved_labels(corpus, replayed, model="m", prompt_version="v")
    assert ev.save_labels(tmp_path, corpus, good) == 1
    cut = [
        replace_prediction(p, predicted=None, span=None, quote=None, reason="run_budget")
        if p.source == "generator"
        else p
        for p in replayed
    ]
    bad = ev.saved_labels(corpus, cut, model="m", prompt_version="v")
    assert bad[0].unclassified and ev.save_labels(tmp_path, corpus, bad) == 0
    kept = load_classification(tmp_path, corpus.calls[ev.SUITE_CALL])
    assert kept is not None and not kept.unclassified and kept.non_answer_rate is not None


def replace_prediction(p: ev.Prediction, **changes: object) -> ev.Prediction:
    return replace(p, **changes)  # type: ignore[arg-type]


def test_an_exception_costs_one_question_not_the_run(tmp_path: Path) -> None:
    gw = replay_gateway(tmp_path)
    items = ev.suite_items()[:6]
    real = gw.complete
    calls = {"n": 0}

    def flaky(**kw: object) -> object:
        calls["n"] += 1
        if kw.get("ref_id") == items[2].id:
            raise RuntimeError("socket closed")
        return real(**kw)  # type: ignore[arg-type]

    gw.complete = flaky  # type: ignore[method-assign]
    preds, completions = ev.classify_items(
        gw, items, prompt=ev.load_classifier_prompt(), run_id="t", workers=3
    )
    assert [p.id for p in preds] == [i.id for i in items]
    assert preds[2].predicted is None and preds[2].reason == "error:RuntimeError"
    assert ev.stopped(preds) == [preds[2]]
    assert len(completions) == 5  # every other question's completion is collected


def _cli_settings(tmp_path: Path, key: str | None) -> Settings:
    return make_settings(
        db_dir=tmp_path / "data",
        raw_dir=tmp_path / "raw",
        llm_cache_dir=tmp_path / "llm-cache",
        llm_mode=LlmMode.REPLAY.value,
        anthropic_api_key=key,
    )


def test_cli_over_replay_writes_a_record_and_exits_0(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(ev, "get_settings", lambda: _cli_settings(tmp_path, "replay-only"))

    def replay(*_a: object, **_k: object) -> Gateway:
        return replay_gateway(tmp_path)

    monkeypatch.setattr(ev, "open_gateway", replay)
    out = tmp_path / "runs"
    result = runner.invoke(app, ["calls", "eval", "--only", "hard", "--yes", "--out", str(out)])
    assert result.exit_code == 0, result.output
    assert "hard: 30 questions" in result.output and "NOT A CLEAN RUN" not in result.output
    (record,) = out.glob("*.json")
    assert json.loads(record.read_text())["scores"]["hard"]["n"] == 30


def test_cli_run_cut_short_exits_1_and_still_writes_its_record(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(ev, "get_settings", lambda: _cli_settings(tmp_path, "replay-only"))

    def no_model(*_a: object, **_k: object) -> Gateway:
        gw = replay_gateway(tmp_path)
        gw.transport = None  # every question gets the plain view
        return gw

    monkeypatch.setattr(ev, "open_gateway", no_model)
    out = tmp_path / "runs"
    result = runner.invoke(app, ["calls", "eval", "--only", "hard", "--yes", "--out", str(out)])
    assert result.exit_code == ev.STOPPED_EXIT_CODE
    assert "NOT A CLEAN RUN: 30 questions" in result.output
    assert len(list(out.glob("*.json"))) == 1


@pytest.mark.parametrize("args", [["--only", "both"], ["--limit", "0"], ["--workers", "0"]])
def test_cli_rejects_bad_options(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, args: list[str]
) -> None:
    monkeypatch.setattr(ev, "get_settings", lambda: _cli_settings(tmp_path, "replay-only"))
    result = runner.invoke(app, ["calls", "eval", "--yes", *args])
    assert result.exit_code == 2


def test_two_records_in_the_same_second_both_survive(tmp_path: Path) -> None:
    record = {"started": "2026-12-06T03:00:00+00:00", "prompt": {"version": "2+rules.2"}}
    a, b = ev.write_record(record, tmp_path), ev.write_record(record, tmp_path)
    assert a != b and a.exists() and b.exists()
