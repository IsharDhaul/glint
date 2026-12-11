"""The budget: $100 a month and $1.00 a run, both enforced before a request is sent (D10, D22).

Spend is the sum of `llm_calls.cost_usd`: month to date for the owner (calendar month, UTC), and
for the run when the caller passes a `run_id`. Before every request the gateway estimates its
cost as an upper bound and refuses if spend plus the estimate would pass either cap.

The estimate (docs/decisions/WT-21.md): input tokens = characters of the system prompt and
messages (and of the tools and the answer's schema, when a chat round sends tools) ÷ 2, priced
at the higher of the input and cache-write rates (the prompt may be written to the cache);
output = `max_tokens` (it caps thinking and answer together) at the output rate.
Prices come from `config/llm.yaml` with the date they were checked. A model with no price, or a
prompt above the size its price covers (Haiku 5.5 above 100,000 tokens), can't be estimated, so
the request isn't sent.
"""

import math
import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any, cast

from glint.contracts.config import ModelPrice
from glint.llm.transport import Request, Usage, canonical

CHARS_PER_TOKEN_ESTIMATE = 2  # deliberately low (English runs ~3–4): the estimate is a ceiling
MTOK = 1_000_000


def month_start(now: datetime) -> datetime:
    return now.astimezone(UTC).replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def iso(ts: datetime) -> str:
    """The `created_at` format `user.sqlite` uses everywhere (glint.user.db.now_utc)."""
    return ts.astimezone(UTC).isoformat(timespec="microseconds")


def month_to_date(con: sqlite3.Connection, owner_id: str, now: datetime) -> float:
    row = con.execute(
        "SELECT COALESCE(SUM(cost_usd), 0) FROM llm_calls WHERE owner_id = ? AND created_at >= ?",
        (owner_id, iso(month_start(now))),
    ).fetchone()
    return float(row[0])


def run_spent(con: sqlite3.Connection, owner_id: str, run_id: str | None) -> float:
    if run_id is None:
        return 0.0
    row = con.execute(
        "SELECT COALESCE(SUM(cost_usd), 0) FROM llm_calls WHERE owner_id = ? AND run_id = ?",
        (owner_id, run_id),
    ).fetchone()
    return float(row[0])


def estimate_input_tokens(request: Request) -> int:
    """Characters ÷ 2 of what the model reads. A request with no tools (every `complete()`) is
    counted exactly as it was before tools existed. A chat round's tools are read too, and so is
    its answer's schema: the API adds its own instructions for using tools on top, so a round's
    margin is thinner than an answer's and everything the request shows is counted."""
    parts = {"system": request["system"], "messages": request["messages"]}
    if "tools" in request:
        parts["tools"] = request["tools"]
        parts["output_config"] = request["output_config"]
    return math.ceil(len(canonical(parts)) / CHARS_PER_TOKEN_ESTIMATE)


def cache_ttls(request: Request) -> set[str]:
    """The TTLs of the request's cache breakpoints: "5m" (the default) or "1h"."""
    blocks: list[dict[str, Any]] = list(request["system"])
    for message in request["messages"]:
        content = message["content"]
        if isinstance(content, list):
            blocks.extend(cast(list[dict[str, Any]], content))
    marks = [cast(dict[str, Any], b["cache_control"]) for b in blocks if "cache_control" in b]
    return {str(m.get("ttl", "5m")) for m in marks}


def estimate_cost(price: ModelPrice, request: Request) -> float | None:
    """An upper bound on what `request` costs; None if the price doesn't cover it.

    Unset cache prices count as uncovered: every request carries a cache breakpoint, so its
    response may report cache tokens that couldn't be priced afterwards. A one-hour breakpoint
    needs the one-hour write price, and the whole prompt is priced at it (the dearer write).
    """
    if price.cache_read_per_mtok is None or price.cache_write_per_mtok is None:
        return None
    write = price.cache_write_per_mtok
    if "1h" in cache_ttls(request):
        if price.cache_write_1h_per_mtok is None:
            return None
        write = max(write, price.cache_write_1h_per_mtok)
    tokens_in = estimate_input_tokens(request)
    if price.max_prompt_tokens is not None and tokens_in > price.max_prompt_tokens:
        return None
    rate_in = max(price.input_per_mtok, write)
    return (tokens_in * rate_in + request["max_tokens"] * price.output_per_mtok) / MTOK


def actual_cost(price: ModelPrice, usage: Usage) -> float:
    """What a response cost, from its usage. Cache prices must be set when cache tokens appear.

    `cache_write_tokens` counts both TTLs; its one-hour share is priced at the one-hour rate.
    """
    if usage.cache_read_tokens and price.cache_read_per_mtok is None:
        raise ValueError("cache reads but no cache_read_per_mtok in config/llm.yaml")
    written_5m = usage.cache_write_tokens - usage.cache_write_1h_tokens
    if written_5m and price.cache_write_per_mtok is None:
        raise ValueError("cache writes but no cache_write_per_mtok in config/llm.yaml")
    if usage.cache_write_1h_tokens and price.cache_write_1h_per_mtok is None:
        raise ValueError("one-hour cache writes but no cache_write_1h_per_mtok in config/llm.yaml")
    return (
        usage.input_tokens * price.input_per_mtok
        + usage.output_tokens * price.output_per_mtok
        + usage.cache_read_tokens * (price.cache_read_per_mtok or 0.0)
        + written_5m * (price.cache_write_per_mtok or 0.0)
        + usage.cache_write_1h_tokens * (price.cache_write_1h_per_mtok or 0.0)
    ) / MTOK


class Verdict(StrEnum):
    OK = "ok"
    MONTHLY = "monthly"
    RUN = "run"
    UNPRICED = "unpriced"


@dataclass(frozen=True)
class BudgetCheck:
    verdict: Verdict
    estimate_usd: float | None
    month_usd: float
    run_usd: float
    warn: bool
    message: str


def check_budget(
    *,
    price: ModelPrice | None,
    request: Request,
    month_usd: float,
    run_usd: float,
    monthly_cap: float,
    run_cap: float,
    warn_fraction: float,
    price_fraction: float = 1.0,
) -> BudgetCheck:
    """Whether `request` may be sent, given what's already spent (including earlier attempts).

    `price_fraction`: the share of list price the request pays (a batched request, WT-68)."""
    model = request["model"]
    est = estimate_cost(price, request) if price is not None else None
    if est is not None:
        est *= price_fraction
    if est is None:
        why = "no price" if price is None else "no cache prices, or a prompt beyond its price"
        return BudgetCheck(
            Verdict.UNPRICED, None, month_usd, run_usd, False, f"{model}: {why} in config/llm.yaml"
        )
    warn = month_usd + est >= warn_fraction * monthly_cap
    if month_usd + est > monthly_cap:
        msg = (
            f"monthly budget: ${month_usd:.2f} spent of ${monthly_cap:.2f}; "
            f"this call could cost up to ${est:.4f}"
        )
        return BudgetCheck(Verdict.MONTHLY, est, month_usd, run_usd, warn, msg)
    if run_usd + est > run_cap:
        msg = (
            f"run budget: ${run_usd:.4f} spent of ${run_cap:.2f}; "
            f"this call could cost up to ${est:.4f}"
        )
        return BudgetCheck(Verdict.RUN, est, month_usd, run_usd, warn, msg)
    return BudgetCheck(Verdict.OK, est, month_usd, run_usd, warn, "")
