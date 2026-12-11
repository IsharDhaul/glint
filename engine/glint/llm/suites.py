"""Recording suites: the model calls a test suite replays, run once for real by `glint llm record`.

A suite is a function `(gateway, run_id) -> list[Completion]` (or `list[Round]`, for a
conversation) that makes exactly the calls its tests will make. `glint llm record <suite>` runs
it in record mode, saving every answer under `engine/tests/fixtures/llm/<suite>/`; the tests then
replay those files and never touch the API.

Suites live beside the code they exercise. Name one here, or pass `package.module:function`
(e.g. `glint.research.suite:run`), so later worktrees don't need to edit this file.
"""

import importlib
import json
from collections.abc import Callable, Sequence
from typing import Any, Literal, cast

from pydantic import BaseModel, Field

from glint.contracts.enums import ChatEffort, LlmSurface, ModelRole
from glint.llm import format as fmt
from glint.llm.chat import Round, ToolSpec
from glint.llm.client import Completion, Gateway
from glint.llm.prompts import PROMPTS_DIR, load_prompt
from glint.llm.transport import LlmError

Suite = Callable[[Gateway, str], Sequence[Completion[Any] | Round]]


class GatewayNote(BaseModel):
    """The gateway check's answer: prose that restates figures, and the model's own conviction."""

    note: str = Field(description="One or two sentences restating two figures exactly as given")
    conviction: float = Field(
        description="0 to 1: how sure you are the figures were copied exactly"
    )


# Illustrative inputs for a fictional company (principle 13): no real company's numbers.
GATEWAY_INPUTS: dict[str, Any] = {
    "company": "Example Corp (illustrative, fictional)",
    "ticker": "EXMP",
    "figures": {
        "revenue_ttm": fmt.format_usd(1_240_000_000),
        "roic": fmt.format_frac(0.152),
        "ev_to_ebit": fmt.format_multiple(14.2),
        "net_debt": fmt.format_usd(-3_400_000_000),
    },
    "as_of": fmt.format_date("2026-11-24"),
}


def gateway_suite(gateway: Gateway, run_id: str) -> list[Completion[Any]]:
    """One call per model role, on the fund surface, with the gateway's own prompt."""
    prompt = load_prompt(PROMPTS_DIR / "gateway_check.md")
    return [
        gateway.complete(
            purpose="gateway_check",
            prompt=prompt,
            inputs=GATEWAY_INPUTS,
            schema=GatewayNote,
            model_role=role,
            surface=LlmSurface.FUND,
            tickers=lambda t: t == "EXMP",
            run_id=run_id,
            ref_kind="suite",
            ref_id="gateway",
        )
        for role in (ModelRole.REASONING, ModelRole.FAST)
    ]


# --- gateway_converse (WT-70): a conversation with two tools, three rounds ----------------------


class SnapshotInput(BaseModel):
    ticker: str = Field(description="The company's ticker, e.g. EXMP")


class HistoryInput(BaseModel):
    company_id: str = Field(description="The id `company_snapshot` returned for the company")
    metric: Literal["roic", "revenue", "operating_margin"] = Field(
        description="Which metric: return on invested capital, revenue or operating margin"
    )


class ConverseAnswer(BaseModel):
    """The conversation check's answer: prose that restates the tool's figures, and the list."""

    answer: str = Field(description="Two or three plain sentences answering the question")
    figures: list[str] = Field(
        description="Every figure restated in `answer`, each exactly as the tool printed it"
    )


CONVERSE_TOOLS = [
    ToolSpec(
        "company_snapshot",
        "Find a company by its ticker. Call this first: it returns the company's id inside "
        "Glint (which `metric_history` needs), its name, sector, fiscal year end and a few "
        "headline figures with their as-of date.",
        SnapshotInput,
    ),
    ToolSpec(
        "metric_history",
        "One metric for one company by fiscal year, oldest first, with its formula and period "
        "basis. Call this after `company_snapshot`, with the id it returned.",
        HistoryInput,
    ),
]

# Fixed tool results for a fictional company (principle 13): illustrative, no real company's
# numbers. Figures are formatted as every tool formats them, with `glint.llm.format`.
CONVERSE_RESULTS: dict[str, dict[str, Any]] = {
    "company_snapshot": {
        "company_id": "c-0042",
        "name": "Example Corp (illustrative, fictional)",
        "ticker": "EXMP",
        "sector": "Software",
        "fiscal_year_end": "December",
        "figures": {
            "revenue_ttm": fmt.format_usd(1_240_000_000),
            "ev_to_ebit": fmt.format_multiple(14.2),
            "net_debt": fmt.format_usd(-3_400_000_000),
        },
        "as_of": fmt.format_date("2026-11-24"),
    },
    "metric_history": {
        "company_id": "c-0042",
        "metric": "roic",
        "formula": "NOPAT ÷ average invested capital",
        "period_basis": "FY",
        "values": [
            {"period": "FY2023", "value": fmt.format_frac(0.118)},
            {"period": "FY2024", "value": fmt.format_frac(0.139)},
            {"period": "FY2025", "value": fmt.format_frac(0.152)},
        ],
    },
}
CONVERSE_QUESTION = (
    "How has Example Corp's return on invested capital moved over its last three fiscal years? "
    "Its ticker is EXMP."
)
CONVERSE_MODEL = "claude-sonnet-5-5"  # fixed here, not read from `chat.default_model`: a recording
CONVERSE_EFFORT = ChatEffort.MEDIUM  # is keyed by its request, whatever the composer starts on
CONVERSE_ROUNDS = 3  # find the company, read the metric, answer


def converse_tool_result(use: dict[str, Any]) -> dict[str, Any]:
    """The fixed result for one tool call, as the `tool_result` block that answers it."""
    result = CONVERSE_RESULTS.get(str(use["name"]))
    if result is None:
        return {
            "type": "tool_result",
            "tool_use_id": use["id"],
            "content": f"no tool named {use['name']!r}",
            "is_error": True,
        }
    text = json.dumps(result, sort_keys=True, indent=2, ensure_ascii=False)
    return {"type": "tool_result", "tool_use_id": use["id"], "content": text}


def converse_suite(gateway: Gateway, run_id: str) -> list[Round]:
    """A conversation of at most three rounds on fixed tool results, in one run.

    The driver here stands in for the loop a caller writes (WT-71's): it appends each round as the
    API returned it, answers every tool call from `CONVERSE_RESULTS`, and asks again. The gateway
    itself asks one round per call.
    """
    prompt = load_prompt(PROMPTS_DIR / "gateway_converse.md")
    messages: list[dict[str, Any]] = [{"role": "user", "content": CONVERSE_QUESTION}]
    rounds: list[Round] = []
    for _ in range(CONVERSE_ROUNDS):
        got = gateway.converse(
            prompt=prompt,
            messages=messages,
            tools=CONVERSE_TOOLS,
            schema=ConverseAnswer,
            model=CONVERSE_MODEL,
            effort=CONVERSE_EFFORT,
            run_id=run_id,
            ref_kind="suite",
            ref_id="gateway_converse",
        )
        rounds.append(got)
        if not got.wants_tools:
            break
        messages.append(got.assistant_message())
        messages.append(
            {"role": "user", "content": [converse_tool_result(use) for use in got.tool_uses]}
        )
    return rounds


SUITES: dict[str, Suite] = {"gateway": gateway_suite, "gateway_converse": converse_suite}


def resolve_suite(name: str) -> tuple[str, Suite]:
    """(folder name, function) for a registered name or a `module:function` path."""
    if name in SUITES:
        return name, SUITES[name]
    if ":" in name:
        module, _, attr = name.partition(":")
        try:
            fn = getattr(importlib.import_module(module), attr)
        except (ImportError, AttributeError) as exc:
            raise LlmError(f"no suite {name!r}: {exc}") from exc
        folder = f"{module.removeprefix('glint.')}.{attr}".replace(".", "_")
        return folder, cast(Suite, fn)
    raise LlmError(f"no suite {name!r}; known: {', '.join(sorted(SUITES))}, or module:function")
