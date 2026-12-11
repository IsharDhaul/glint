"""The screen tools: list the presets, and run one or a screen Nebula wrote (CHAT.md §4).

`run_screen` calls the screen engine on the build, as `POST /api/screen` does, and stores nothing:
no saved screen, no run. A screen Nebula wrote is printed with its filters, every count and rank
from it is marked a choice, and its card opens it in the screener through `/screener?s=…`.
"""

import json
from typing import Any

from pydantic import Field, ValidationError

from glint.contracts.api import (
    CellNote,
    CellValue,
    NearMiss,
    Preset,
    ResultRow,
    ScreenResponse,
)
from glint.contracts.enums import ChatFigureSource, Unit
from glint.contracts.metrics import MetricRegistry
from glint.contracts.screen import CATEGORICAL_FIELDS, PCT_RANK_CMPS, Screen
from glint.core.errors import ContractError
from glint.llm import format as fmt
from glint.nebula.lz import compress_to_encoded_uri_component
from glint.nebula.tools.base import (
    Printer,
    Tool,
    ToolContext,
    ToolInput,
    ToolOutput,
    count_words,
    failed,
    null_text,
    reason,
)
from glint.screen.engine import RANK_SCORE, run_screen
from glint.screen.presets import load_presets
from glint.screen.validate import InvalidScreenError

TOP_ROWS = 10
"""How many results and near misses `run_screen` prints. Plumbing: it bounds a result's length;
the totals are always printed, and the card opens the whole screen."""

UNIVERSE_RULES = {
    "exchanges": "not on the screen's exchanges",
    "sectors_include": "outside the sectors the screen includes",
    "sectors_exclude": "in a sector the screen excludes",
    "exclude_kinds": "not an operating company (a fund, a shell, a blank-cheque company)",
    "include_foreign_filers": "a foreign filer",
    "include_stale": "stale: no recent annual report",
    "include_no_facts": "no XBRL financial facts",
    "market_cap_min": "below the market-cap floor",
    "market_cap_max": "above the market-cap ceiling",
    "avg_dollar_volume_min": "below the dollar-volume floor",
    "max_days_since_filing": "last filing too old",
}


class ListPresetsInput(ToolInput):
    pass


def list_presets(ctx: ToolContext, i: ListPresetsInput) -> ToolOutput:
    presets = load_presets(ctx.build.registry)
    lines = ["Glint's preset screens. Run one with run_screen and its id."]
    for p in presets.values():
        kind = "a risk screen: each match is a question" if p.kind.value == "red_flags" else ""
        lines.append(f"- {p.id}: {p.name}. {p.summary}" + (f" ({kind})" if kind else ""))
    return ToolOutput(
        text="\n".join(lines),
        summary=count_words(len(presets), "preset"),
        view={"presets": [{"id": p.id, "name": p.name} for p in presets.values()]},
    )


class RunScreenInput(ToolInput):
    preset: str = Field(
        description="A preset's id from list_presets, e.g. quality-compounders. Empty when you "
        "send your own screen"
    )
    screen: str = Field(
        description="Your own screen as JSON text in Glint's screen DSL (see the tool's "
        "description). Empty when you run a preset"
    )


def _cell(column: str, value: CellValue, registry: MetricRegistry, note: CellNote | None) -> str:
    if value is None:
        return null_text(note)
    if isinstance(value, bool):
        return fmt.format_bool(value)
    if isinstance(value, str):
        return value
    if column == RANK_SCORE:
        return fmt.format_score(value)
    d = registry.get(column)
    return fmt.format_metric(d.id, d.unit, value) if d else fmt.format_value(Unit.TEXT, value)


def _column_name(column: str, registry: MetricRegistry) -> str:
    if column == RANK_SCORE:
        return "Rank score"
    d = registry.get(column)
    return d.name if d else column.capitalize()


def _row(
    p: Printer, row: ResultRow, columns: list[str], registry: MetricRegistry, choice: bool
) -> None:
    name = row.display_name or row.name
    head = f"{row.ticker} ({name}; {row.sector.value})"
    if row.rank is not None:
        head = f"Rank {fmt.format_count(row.rank)}: {head}"
    p.line(head)
    for column in columns:
        if column in CATEGORICAL_FIELDS:
            continue
        note = row.notes.get(column)
        value = row.values.get(column)
        d = registry.get(column)
        p.add(
            f"{row.ticker} {_column_name(column, registry)}",
            _cell(column, value, registry, note),
            value=value,
            unit=d.unit if d else (Unit.SCORE if column == RANK_SCORE else None),
            source=ChatFigureSource.SCREEN if column == RANK_SCORE else ChatFigureSource.METRIC,
            ticker=row.ticker,
            metric_id=d.id if d else None,
            basis=d.basis if d else None,
            note=note if value is None else None,
            choice=choice and column == RANK_SCORE,
        )


def _near_miss(nm: NearMiss, registry: MetricRegistry) -> str:
    name = nm.display_name or nm.name
    if nm.value is None:
        got = f"{null_text(nm.note)} ({reason(nm.note)})"
    elif nm.cmp in PCT_RANK_CMPS and isinstance(nm.value, float):
        got = f"percentile {fmt.format_percentile(nm.value)}"
    else:
        got = _cell(nm.metric, nm.value, registry, nm.note)
    return f"- {nm.ticker} ({name}; {nm.sector.value}): failed only “{nm.failed_label}”, at {got}"


def _resolve(
    registry: MetricRegistry, preset_id: str, text: str
) -> tuple[Screen, str, Preset | None] | ToolOutput:
    """(the screen, the link that opens it in the screener, its preset if it is one), or why
    there is nothing to run."""
    if bool(preset_id) == bool(text):
        return failed("Give either a preset id or your own screen as JSON, not both and not none.")
    if text:
        try:
            screen = Screen.model_validate(json.loads(text))
        except json.JSONDecodeError as exc:
            return failed(f"The screen isn't valid JSON: {exc.msg}.")
        except ValidationError as exc:
            first = exc.errors()[0]
            where = ".".join(str(x) for x in first["loc"]) or "the screen"
            return failed(f"The screen doesn't fit Glint's screen DSL: {where}: {first['msg']}.")
        return screen, f"/screener?s={compress_to_encoded_uri_component(_canonical(screen))}", None
    try:
        presets = load_presets(registry)
    except ContractError as exc:
        return failed(f"The presets can't be read: {exc.message}")
    preset = presets.get(preset_id)
    if preset is None:
        return failed(f"No preset {preset_id!r}. The presets are: {', '.join(presets)}.")
    return preset.screen, f"/screener?preset={preset_id}", preset


def _funnel(p: Printer, response: ScreenResponse, custom: bool) -> None:
    def count(label: str, n: int, extra: str = "") -> None:
        p.add(
            label,
            fmt.format_count(n),
            value=float(n),
            unit=None,
            source=ChatFigureSource.SCREEN,
            choice=custom,
            extra=extra,
        )

    p.line("Funnel: each step, how many companies remain, and how many it removed.")
    for step in response.funnel:
        if step.index == 0:
            count("Companies in the screen's universe", step.remaining)
            if step.removed:
                rules = "; ".join(
                    f"{fmt.format_count(n)} {UNIVERSE_RULES.get(rule, rule)}"
                    for rule, n in (step.removed_by or {}).items()
                    if n
                )
                p.line(
                    f"  Left out of the universe before any filter: "
                    f"{fmt.format_count(step.removed)}" + (f" ({rules})" if rules else "") + "."
                )
            continue
        extra = f"removed {fmt.format_count(step.removed)}"
        if step.removed_missing:
            extra += f", of which {fmt.format_count(step.removed_missing)} had no data to test"
        if step.binding:
            extra += "; the filter that removed the most"
        count(f"Remaining after “{step.label}”", step.remaining, extra)
    p.line()
    count("Companies that pass every filter", response.total)


def run_screen_tool(ctx: ToolContext, i: RunScreenInput) -> ToolOutput:
    registry = ctx.build.registry
    resolved = _resolve(registry, i.preset.strip(), i.screen.strip())
    if isinstance(resolved, ToolOutput):
        return resolved
    screen, href, preset = resolved
    custom = preset is None
    try:
        response = run_screen(ctx.build.cursor(), screen, registry).response
    except InvalidScreenError as exc:
        issues = "; ".join(
            f"{'.'.join(str(x) for x in issue.path)}: {issue.message}" for issue in exc.issues
        )
        return failed(f"The screen can't run on this build: {issues}.")

    p = Printer(ctx.ids)
    if preset is None:
        p.line(
            f"Screen “{screen.name}”, written for this question: its filters are a choice, "
            "not a preset. Say so, and list them under choices."
        )
    else:
        p.line(f"Preset “{screen.name}” ({preset.id}).")
        p.line(f"How to read it: {preset.how_to_read}")
        for miss in preset.misses:
            p.line(f"What it misses: {miss}")
    prices = response.as_of.prices.isoformat() if response.as_of.prices else "no price date"
    p.line(f"Run on build {ctx.build.build_id}; prices as of {prices}.")
    p.line()
    _funnel(p, response, custom)
    shown = response.results[:TOP_ROWS]
    if shown:
        order = "ranked" if screen.rank is not None else "in the screen's sort order"
        p.line(
            f"The first {count_words(len(shown), 'result')} of "
            f"{fmt.format_count(response.total)}, {order}:"
        )
        for row in shown:
            _row(p, row, screen.columns, registry, custom)
    else:
        p.line("No company passes every filter.")
    if response.near_misses:
        p.line()
        misses = response.near_misses[:TOP_ROWS]
        p.line(
            f"Near misses (failed exactly one filter), closest first; "
            f"{count_words(len(misses), 'company', 'companies')} of "
            f"{fmt.format_count(len(response.near_misses))} shown:"
        )
        for nm in misses:
            p.line(_near_miss(nm, registry))
    for warning in response.warnings:
        p.line(f"Warning: {warning}")
    view: dict[str, Any] = {
        "href": href,
        "name": screen.name,
        "preset": preset.id if preset else None,
        "custom": custom,
        "screen": screen.model_dump(mode="json", exclude_defaults=True) if custom else None,
        "total": response.total,
        "universe_count": response.universe_count,
        "funnel": [s.model_dump(mode="json") for s in response.funnel],
        "tickers": [r.ticker for r in response.results],
    }
    return p.output(
        f"{count_words(response.total, 'company passes', 'companies pass')} of "
        f"{fmt.format_count(response.universe_count)}",
        view=view,
    )


def _canonical(screen: Screen) -> str:
    """The screen as the screener's link carries it: JSON with only what was set, plus the two
    keys its decoder requires (`dsl_version`, `name`)."""
    body = screen.model_dump(mode="json", exclude_defaults=True)
    return json.dumps(
        {"dsl_version": screen.dsl_version, "name": screen.name, **body},
        ensure_ascii=False,
        separators=(",", ":"),
    )


SCREEN_DSL = (
    "Your own screen is a JSON object such as "
    '{"dsl_version":1,"name":"Profitable and growing","filters":{"op":"and","children":['
    '{"metric":"roic","cmp":"gte","value":0.15},'
    '{"metric":"net_debt_to_ebitda","cmp":"lte","value":2,"missing":"pass"}]},'
    '"columns":["ticker","name","sector","roic","net_debt_to_ebitda"],"limit":50}. '
    "`metric` is a metric id from metric_catalog, or sector, exchange or kind. Comparators: "
    "gt, gte, lt, lte, between (value [low, high]), eq, neq, in (a list of names), is_null, "
    "not_null, pct_rank_gte and pct_rank_lte (value from 0 to 1; add "
    '"within":"sector" to rank inside each sector). Fractions are fractions: 15% is 0.15. '
    '`"missing":"pass"` lets a company with no value through a filter; the default fails it. '
    'Optional: "universe" (e.g. {"sectors_include":["Technology"],"market_cap_min":1000000000}), '
    '"rank" ({"factors":[{"metric":"roic","weight":1}]}; then add "rank_score" to the columns), '
    '"sort" ({"by":"roic","dir":"desc"}). Each child of the top-level "and" is one funnel step.'
)

TOOLS: tuple[Tool, ...] = (
    Tool(
        "list_presets",
        "Glint's preset screens: each one's id, name and what it looks for. Call it when the "
        "person asks for a kind of company and you need to see whether a preset already tests "
        "that idea.",
        ListPresetsInput,
        list_presets,
        lambda i: "Listing the presets",
    ),
    Tool(
        "run_screen",
        "Run a screen on the build: a preset by its id, or one you write. Returns the funnel "
        "(how many companies each filter removed, and how many of those had no data to test), "
        "how many companies the universe leaves out and why, the first ten results with their "
        "columns, and the near misses that failed exactly one filter. Nothing is saved. Prefer "
        "a preset when one tests the person's idea; write your own only when none does, and "
        "then say the filters are your choice. " + SCREEN_DSL,
        RunScreenInput,
        run_screen_tool,
        lambda i: f"Running {i.preset}" if i.preset.strip() else "Running a screen",
    ),
)
