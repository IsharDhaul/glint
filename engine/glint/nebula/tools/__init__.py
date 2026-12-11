"""Nebula's tools (docs/nebula/CHAT.md §4): read-only, in process, and free.

    result = run_tool(ctx, "company_snapshot", {"ticker": "ADBE", "categories": []})
    result.text      # what the model reads: every figure formatted as the page shows it
    result.figures   # the same figures with where they came from

`TOOLS` is every tool by name; `specs()` is what `Gateway.converse` is given. The set is sent
sorted by name and must not change within a conversation (docs/decisions/WT-70.md), so adding a
tool is a new prompt version.

Not tools, on purpose: generating a report, making a pitch, starting a debate, fetching a filing,
evidence since a date. Each spends money or writes, so each is a card the person clicks (C3).
"""

import logging
from typing import Any

from pydantic import ValidationError

from glint.llm.chat import ToolSpec
from glint.nebula.tools import company, filings, fund, meta, screens, stored, valuation
from glint.nebula.tools.base import (
    SYNTHETIC_NOTICE,
    Ids,
    Tool,
    ToolContext,
    ToolOutput,
    failed,
)

log = logging.getLogger(__name__)

TOOLS: dict[str, Tool] = {
    t.name: t
    for group in (company, screens, filings, valuation, stored, fund, meta)
    for t in group.TOOLS
}


def specs() -> list[ToolSpec]:
    return [t.spec() for t in TOOLS.values()]


def label(name: str, raw: dict[str, Any]) -> str:
    """The step in words while it runs, e.g. "Reading ADBE’s metrics"."""
    tool = TOOLS.get(name)
    if tool is None:
        return f"Calling {name}"
    try:
        return tool.label(tool.input.model_validate(raw))
    except ValidationError:
        return f"Calling {name}"


def run_tool(ctx: ToolContext, name: str, raw: dict[str, Any]) -> ToolOutput:
    """Run one tool call. Never raises: an unknown tool, an input that doesn't fit, and a tool
    that failed are each a result the model reads. A synthetic build's result says so."""
    tool = TOOLS.get(name)
    if tool is None:
        return failed(f"No tool named {name!r}. The tools are: {', '.join(sorted(TOOLS))}.")
    try:
        parsed = tool.input.model_validate(raw)
    except ValidationError as exc:
        first = exc.errors()[0]
        where = ".".join(str(x) for x in first["loc"]) or "the input"
        return failed(f"{name} can't take that input: {where}: {first['msg']}.")
    try:
        out = tool.run(ctx, parsed)
    except Exception as exc:  # a tool's failure is its result, never a dead reply
        log.exception("nebula_tool_failed", extra={"tool": name})
        return failed(f"{name} failed ({type(exc).__name__}). Nothing was read; say so.")
    if ctx.build.synthetic and out.ok and SYNTHETIC_NOTICE not in out.text:
        out.text = f"{SYNTHETIC_NOTICE}\n\n{out.text}"
    return out


__all__ = [
    "TOOLS",
    "Ids",
    "Tool",
    "ToolContext",
    "ToolOutput",
    "failed",
    "label",
    "run_tool",
    "specs",
]
