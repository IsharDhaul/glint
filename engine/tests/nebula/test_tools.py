"""Every tool on the synthetic world and the frozen Adobe world: what it prints, how a figure is
formatted and where it says it came from, what an error looks like, and that nothing is written.

Sockets are blocked for every test (tests/conftest.py), so a tool that reached for the network
would fail here."""

import hashlib
import json
import re
from pathlib import Path
from typing import Any

import pytest

from glint.api.lzstring import decompress_from_encoded_uri_component
from glint.contracts.enums import ChatFigureSource, NoteCode
from glint.contracts.nebula import ChatFigure
from glint.contracts.screen import Screen
from glint.filingtext.service import cached_filing_text
from glint.llm import grounding
from glint.llm.chat import MAX_OPTIONAL_PARAMETERS, MAX_STRICT_TOOLS, MAX_UNION_PARAMETERS
from glint.llm.chat import schema_load as load
from glint.nebula import tools
from glint.nebula.loop import NebulaAnswer
from glint.nebula.lz import compress_to_encoded_uri_component
from glint.nebula.tools.base import REASON_WORDS, SYNTHETIC_NOTICE
from glint.nebula.world import World
from tests.nebula.conftest import context

REPO = Path(__file__).resolve().parents[3]

# One valid call per tool, on each world.
SYNTHETIC_CALLS: list[tuple[str, dict[str, Any]]] = [
    ("find_company", {"query": "Synthetic Co 0001"}),
    ("company_snapshot", {"ticker": "SYN0001", "categories": ["profitability", "valuation"]}),
    ("metric_history", {"ticker": "SYN0001", "metric": "roic"}),
    ("explain_metric", {"ticker": "SYN0001", "metric": "roic"}),
    ("metric_catalog", {"category": "quality"}),
    ("financials", {"ticker": "SYN0001", "basis": "ttm", "line_items": [], "periods": 2}),
    ("prices", {"ticker": "SYN0001"}),
    ("list_presets", {}),
    ("run_screen", {"preset": "quality-compounders", "screen": ""}),
    ("filing_text", {"ticker": "SYN0001"}),
    ("valuation", {"ticker": "SYN0001"}),
    ("comps", {"ticker": "SYN0001"}),
    ("stored_research", {"ticker": "SYN0001"}),
    ("stored_pitch", {"ticker": "SYN0001"}),
    ("fund_state", {}),
    ("mandate", {}),
    ("ledger", {"tail": 5}),
    ("build_meta", {}),
]
RAW_NUMBER = re.compile(r"(?<![\w.])0\.\d{3,}")  # a fraction printed raw, e.g. 0.1524


def digests(world: World) -> dict[str, str]:
    """A hash of the world's two databases, and of any write-ahead log that holds something: a
    write that had not reached the main file yet would sit there. A reader of a WAL database
    creates an empty log and a shared-memory index beside it (`-shm`); neither is data."""
    out: dict[str, str] = {}
    for base in (world.build.path, world.user_db.path):
        for p in sorted(base.parent.glob(base.name + "*")):
            if p.name.endswith("-shm") or p.stat().st_size == 0:
                continue
            out[p.name] = hashlib.sha256(p.read_bytes()).hexdigest()
    return out


def suite_ticker(world: World) -> str:
    """The synthetic company the research suite gave filing rows (and the world a report)."""
    row = (
        world.build.cursor()
        .execute("SELECT c.primary_ticker FROM companies c JOIN financials f USING (cik) LIMIT 1")
        .fetchone()
    )
    assert row is not None
    return str(row[0])


def test_the_tools_are_the_brief_s_eighteen_and_fit_the_api_s_schema_limits() -> None:
    assert sorted(tools.TOOLS) == sorted(
        "find_company company_snapshot metric_history explain_metric metric_catalog financials "
        "prices list_presets run_screen filing_text valuation comps stored_research stored_pitch "
        "fund_state mandate ledger build_meta".split()
    )
    specs = tools.specs()
    assert len(specs) <= MAX_STRICT_TOOLS
    schemas = [s.param()["input_schema"] for s in specs]
    schemas.append(NebulaAnswer.model_json_schema())
    loads = [load(s) for s in schemas]
    assert sum(o for o, _ in loads) <= MAX_OPTIONAL_PARAMETERS
    assert sum(u for _, u in loads) <= MAX_UNION_PARAMETERS
    # Every tool input is strict: nothing optional, no extra keys.
    for s in specs:
        schema = s.param()["input_schema"]
        assert schema.get("additionalProperties") is False, s.name
        assert sorted(schema.get("required", [])) == sorted(schema.get("properties", {})), s.name


@pytest.mark.parametrize(("name", "raw"), SYNTHETIC_CALLS, ids=[c[0] for c in SYNTHETIC_CALLS])
def test_each_tool_answers_on_the_synthetic_world_and_writes_nothing(
    synthetic: World, name: str, raw: dict[str, Any]
) -> None:
    if "ticker" in raw:
        raw = {**raw, "ticker": suite_ticker(synthetic)}
    before = digests(synthetic)
    ctx = context(synthetic)
    out = tools.run_tool(ctx, name, raw)
    assert out.ok, out.error
    assert out.summary and out.text
    # Principle 13: a synthetic build's result says its companies are fictional.
    assert out.text.startswith(SYNTHETIC_NOTICE)
    # No raw fraction reaches the model: "0.152" would not license "15.2%".
    assert not RAW_NUMBER.search(out.text), RAW_NUMBER.search(out.text)
    for f in out.figures:
        ChatFigure.model_validate(f.model_dump())
        assert f"[{f.id}]" in out.text and f.text in out.text
        assert (f.value is None) == (f.text in {"—", "n/m"}), f
        if f.value is None:
            assert f.note is not None and REASON_WORDS[f.note.code].split(":")[0] in out.text
    assert len({f.id for f in out.figures}) == len(out.figures)
    # Every figure the tool registered is one the grounding check can read back from its text.
    printed, _ = grounding.allowed_figures(out.text, [])
    for f in out.figures:
        for token in grounding.figures(f.text):
            if not isinstance(token, str):
                assert any(token.matches(s) for s in printed.get(token.value, [])), f
    assert digests(synthetic) == before


def test_ids_go_on_across_calls_and_are_unique_in_a_chat(synthetic: World) -> None:
    ctx = context(synthetic)
    ticker = suite_ticker(synthetic)
    first = tools.run_tool(ctx, "prices", {"ticker": ticker})
    second = tools.run_tool(ctx, "valuation", {"ticker": ticker})
    ids = [f.id for f in (*first.figures, *second.figures)]
    assert ids == [f"f{n}" for n in range(1, len(ids) + 1)]


def test_a_metric_carries_its_basis_period_and_filing(synthetic: World) -> None:
    ctx = context(synthetic)
    ticker = suite_ticker(synthetic)
    out = tools.run_tool(ctx, "company_snapshot", {"ticker": ticker, "categories": []})
    by_metric = {f.metric_id: f for f in out.figures}
    margin = by_metric["operating_margin"]
    assert margin.source is ChatFigureSource.METRIC and margin.ticker == ticker
    assert margin.text.endswith("%") and margin.basis is not None
    # The suite company's trailing figures were "filed" in its made-up 10-Q.
    assert margin.accession == "0009000001-25-000031" and str(margin.period_end) == "2025-09-30"
    assert "accession 0009000001-25-000031" in out.text


def test_a_null_metric_is_printed_with_its_reason_in_words_never_a_number(
    synthetic: World,
) -> None:
    ctx = context(synthetic)
    row = (
        synthetic.build.cursor()
        .execute(
            "SELECT s.ticker, n.metric_id, n.code FROM metric_notes n JOIN metrics_snapshot s"
            " USING (cik) WHERE n.code IN ('NEGATIVE_DENOMINATOR', 'MISSING_INPUT') LIMIT 1"
        )
        .fetchone()
    )
    assert row is not None
    ticker, metric, code = row
    out = tools.run_tool(ctx, "company_snapshot", {"ticker": ticker, "categories": []})
    figure = next(f for f in out.figures if f.metric_id == metric)
    assert figure.value is None and figure.text in {"—", "n/m"}
    assert figure.note is not None and figure.note.code is NoteCode(code)
    line = next(ln for ln in out.text.splitlines() if ln.startswith(f"[{figure.id}]"))
    assert REASON_WORDS[NoteCode(code)] in line
    assert not re.search(r": \S*\d", line.split(" (", 1)[0].rsplit(":", 1)[-1])


def test_errors_are_results_the_model_can_read(synthetic: World) -> None:
    ctx = context(synthetic)
    cases: list[tuple[str, dict[str, Any], str]] = [
        ("company_snapshot", {"ticker": "NOPE", "categories": []}, "No company with ticker"),
        ("metric_history", {"ticker": suite_ticker(synthetic), "metric": "nope"}, "No metric"),
        ("run_screen", {"preset": "nope", "screen": ""}, "No preset"),
        ("run_screen", {"preset": "", "screen": ""}, "either a preset id or your own screen"),
        ("run_screen", {"preset": "", "screen": "{not json"}, "isn't valid JSON"),
        ("run_screen", {"preset": "", "screen": '{"filters": 7}'}, "doesn't fit"),
        (
            "run_screen",
            {
                "preset": "",
                "screen": json.dumps(
                    {
                        "dsl_version": 1,
                        "name": "Bad",
                        "filters": {
                            "op": "and",
                            "children": [{"metric": "nope", "cmp": "gt", "value": 1}],
                        },
                    }
                ),
            },
            "can't run on this build",
        ),
        ("no_such_tool", {}, "No tool named"),
        ("prices", {"symbol": "SYN0001"}, "can't take that input"),
    ]
    for name, raw, words in cases:
        out = tools.run_tool(ctx, name, raw)
        assert not out.ok and out.error and words in out.text, (name, out.text)
        assert out.figures == [] and out.excerpts == []


def test_a_screen_nebula_writes_is_a_choice_and_opens_in_the_screener(synthetic: World) -> None:
    ctx = context(synthetic)
    written = {
        "dsl_version": 1,
        "name": "High returns",
        "filters": {"op": "and", "children": [{"metric": "roic", "cmp": "gte", "value": 0.1}]},
        "columns": ["ticker", "name", "roic"],
        "limit": 5,
    }
    out = tools.run_tool(ctx, "run_screen", {"preset": "", "screen": json.dumps(written)})
    assert out.ok and out.view is not None and out.view["custom"] is True
    assert "its filters are a choice" in out.text
    counts = [f for f in out.figures if f.source is ChatFigureSource.SCREEN]
    assert counts and all(f.choice for f in counts)
    encoded = out.view["href"].removeprefix("/screener?s=")
    opened = Screen.model_validate(json.loads(decompress_from_encoded_uri_component(encoded)))
    assert opened == Screen.model_validate(written)
    preset = tools.run_tool(ctx, "run_screen", {"preset": "quality-compounders", "screen": ""})
    assert preset.view is not None and preset.view["href"] == "/screener?preset=quality-compounders"
    assert not any(f.choice for f in preset.figures)
    assert "had no data to test" in preset.text or "removed" in preset.text


def test_valuation_figures_are_choices_and_their_inputs_are_facts(synthetic: World) -> None:
    ctx = context(synthetic)
    out = tools.run_tool(ctx, "valuation", {"ticker": suite_ticker(synthetic)})
    outputs = [f for f in out.figures if f.source is ChatFigureSource.VALUATION]
    inputs = [f for f in out.figures if f.source is not ChatFigureSource.VALUATION]
    assert outputs and all(f.choice for f in outputs)
    assert inputs and not any(f.choice for f in inputs)
    assert out.text.index("Reverse DCF first") < out.text.index("DCF value per share")


def test_the_fund_tools_read_the_illustrative_fund(synthetic: World) -> None:
    ctx = context(synthetic)
    state = tools.run_tool(ctx, "fund_state", {})
    assert "no real money" in state.text and state.figures
    assert all(f.source is ChatFigureSource.FUND for f in state.figures)
    limits = tools.run_tool(ctx, "mandate", {})
    assert [f.text for f in limits.figures][:3] == ["15.0%", "35.0%", "5.0%"]
    ledger = tools.run_tool(ctx, "ledger", {"tail": 500})
    assert "The chain verifies" in ledger.text and ledger.text.count("\n- Event ") == 50


def test_the_frozen_world_traces_a_metric_to_tag_and_accession(frozen: World) -> None:
    ctx = context(frozen)
    out = tools.run_tool(ctx, "explain_metric", {"ticker": "adbe", "metric": "roic"})
    assert out.ok and "Formula: nopat_ttm / average invested capital" in out.text
    stored = out.figures[0]
    assert stored.metric_id == "roic" and stored.text == "59.4%"
    assert stored.accession == "0000796343-26-000156"
    inputs = {f.label: f for f in out.figures[1:]}
    equity = inputs["equity_mrq"]
    assert equity.source is ChatFigureSource.LINE_ITEM and equity.tag == "StockholdersEquity"
    assert equity.accession and equity.line_item == "equity" and equity.text.startswith("$")
    assert out.summary == "the formula and 13 inputs"


def test_the_frozen_world_quotes_the_annual_report_verbatim(frozen: World) -> None:
    ctx = context(frozen)
    out = tools.run_tool(ctx, "filing_text", {"ticker": "ADBE"})
    assert out.ok and out.excerpts
    first = out.excerpts[0]
    assert first.id == "e1" and first.accession == "0000796343-26-000003"
    assert first.text == "Adobe’s mission is to empower everyone to create."
    assert f"[e1] “{first.text}”" in out.text and first.end - first.start == len(first.text)
    missing = tools.run_tool(ctx, "filing_text", {"ticker": "ORCL"})
    assert missing.ok and missing.summary == "not fetched yet" and missing.excerpts == []
    assert missing.view is not None and missing.view["null_reason"] == "not_fetched"


FROZEN_CALLS: list[tuple[str, dict[str, Any]]] = [
    ("explain_metric", {"ticker": "ADBE", "metric": "roic"}),  # recomputes from the raw files
    ("filing_text", {"ticker": "ADBE"}),
    ("company_snapshot", {"ticker": "ADBE", "categories": []}),
    ("metric_history", {"ticker": "ADBE", "metric": "gross_margin"}),
    ("financials", {"ticker": "ADBE", "basis": "fy", "line_items": ["revenue"], "periods": 3}),
    ("prices", {"ticker": "ADBE"}),
    ("valuation", {"ticker": "ADBE"}),
    ("comps", {"ticker": "ADBE"}),
    ("fund_state", {}),
    ("stored_research", {"ticker": "ADBE"}),
]


@pytest.mark.parametrize(("name", "raw"), FROZEN_CALLS, ids=[c[0] for c in FROZEN_CALLS])
def test_each_tool_on_real_figures_writes_to_neither_database(
    frozen: World, name: str, raw: dict[str, Any]
) -> None:
    before = digests(frozen)
    out = tools.run_tool(context(frozen), name, raw)
    assert out.ok, out.error
    assert not RAW_NUMBER.search(out.text), RAW_NUMBER.search(out.text)
    assert digests(frozen) == before


def test_the_default_filing_reader_reads_the_disk_and_says_what_is_missing(frozen: World) -> None:
    """With no reader of its own a world uses `cached_filing_text`: here the raw folder holds no
    SEC download, so the tool says so, fetches nothing (sockets are blocked) and writes nothing."""
    ctx = context(frozen)
    ctx.filing_reader = cached_filing_text
    before = digests(frozen)
    out = tools.run_tool(ctx, "filing_text", {"ticker": "ADBE"})
    assert out.ok and out.excerpts == [] and out.summary == "no annual report available"
    assert out.view is not None and out.view["null_reason"] == "unavailable"
    assert digests(frozen) == before


def test_the_frozen_world_says_it_is_trimmed(frozen: World) -> None:
    out = tools.run_tool(context(frozen), "build_meta", {})
    assert "Trimmed fixture" in out.text and SYNTHETIC_NOTICE not in out.text
    assert out.figures[0].text == "34"


def test_reason_words_are_the_page_s(synthetic: World) -> None:
    source = (REPO / "web" / "src" / "lib" / "notes.ts").read_text()
    page = dict(re.findall(r'^\s+([A-Z_]+): \{ shown: "[^"]+", label: "([^"]+)" \}', source, re.M))
    assert page == {code.value: words for code, words in REASON_WORDS.items()}


def test_the_link_encoder_matches_the_js_library() -> None:
    vectors = json.loads((REPO / "engine" / "tests" / "api" / "lz_vectors.json").read_text())
    for v in vectors["vectors"]:
        assert compress_to_encoded_uri_component(v["text"]) == v["encoded"]
        assert decompress_from_encoded_uri_component(v["encoded"]) == v["text"]
