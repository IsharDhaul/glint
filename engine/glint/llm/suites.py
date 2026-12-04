"""Recording suites: the model calls a test suite replays, run once for real by `glint llm record`.

A suite is a function `(gateway, run_id) -> list[Completion]` that makes exactly the calls its
tests will make. `glint llm record <suite>` runs it in record mode, saving every answer under
`engine/tests/fixtures/llm/<suite>/`; the tests then replay those files and never touch the API.

Suites live beside the code they exercise. Name one here, or pass `package.module:function`
(e.g. `glint.research.suite:run`), so later worktrees don't need to edit this file.
"""

import importlib
from collections.abc import Callable
from typing import Any, cast

from pydantic import BaseModel, Field

from glint.contracts.enums import LlmSurface, ModelRole
from glint.llm import format as fmt
from glint.llm.client import Completion, Gateway
from glint.llm.prompts import PROMPTS_DIR, load_prompt
from glint.llm.transport import LlmError

Suite = Callable[[Gateway, str], list[Completion[Any]]]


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


SUITES: dict[str, Suite] = {"gateway": gateway_suite}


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
