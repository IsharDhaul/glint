"""Month-to-date model spend against the budget: `glint llm usage` and `GET /api/usage`.

Every number is a sum over `llm_calls` (the rows metering writes) or a value from config; nothing
here estimates. The month is the UTC calendar month, the same window the budget enforces.
"""

import sqlite3
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from glint.contracts.config import ModelPrice
from glint.contracts.llm import UsageByPurpose, UsageResponse
from glint.llm.budget import MTOK, iso, month_start
from glint.llm.config import GatewayConfig


def usage_summary(
    con: sqlite3.Connection, owner_id: str, now: datetime, cfg: GatewayConfig
) -> UsageResponse:
    start = month_start(now)
    where = "WHERE owner_id = ? AND created_at >= ?"
    args = (owner_id, iso(start))
    total = con.execute(
        f"SELECT COUNT(*), COALESCE(SUM(cost_usd), 0), COALESCE(SUM(cache_hit), 0)"
        f" FROM llm_calls {where}",
        args,
    ).fetchone()
    by_purpose = con.execute(
        f"SELECT purpose, COUNT(*), COALESCE(SUM(cost_usd), 0) FROM llm_calls {where}"
        " GROUP BY purpose ORDER BY SUM(cost_usd) DESC, purpose",
        args,
    ).fetchall()
    return UsageResponse(
        build_id=None,
        month=start.date(),
        spent_usd=float(total[1]),
        monthly_budget_usd=cfg.monthly_budget_usd,
        run_budget_usd=cfg.run_budget_usd,
        warn_fraction=cfg.warn_fraction,
        calls=int(total[0]),
        cache_hits=int(total[2]),
        by_purpose=[
            UsageByPurpose(purpose=p, calls=int(n), cost_usd=float(c)) for p, n, c in by_purpose
        ],
        model_available=cfg.model_available,
    )


@dataclass(frozen=True)
class PromptCache:
    """The month's prompt-cache tokens, summed from `llm_calls` (WT-68)."""

    prompt_tokens: int  # every input token: uncached, read and written
    read_tokens: int
    write_tokens: int  # both TTLs
    write_1h_tokens: int

    @property
    def hit_rate(self) -> float | None:
        """Share of prompt tokens read from the cache; None with no prompt tokens."""
        return self.read_tokens / self.prompt_tokens if self.prompt_tokens else None


def prompt_cache(con: sqlite3.Connection, owner_id: str, now: datetime) -> PromptCache:
    row = con.execute(
        "SELECT COALESCE(SUM(input_tokens + cache_read_tokens + cache_write_tokens), 0),"
        " COALESCE(SUM(cache_read_tokens), 0), COALESCE(SUM(cache_write_tokens), 0),"
        " COALESCE(SUM(cache_write_1h_tokens), 0)"
        " FROM llm_calls WHERE owner_id = ? AND created_at >= ?",
        (owner_id, iso(month_start(now))),
    ).fetchone()
    return PromptCache(*(int(v) for v in row))


# --- by purpose and model, with savings (WT-68 step 5) ------------------------------------------


class GroupBy(StrEnum):
    PURPOSE = "purpose"
    MODEL = "model"


@dataclass(frozen=True)
class UsageGroup:
    """The month's calls for one purpose, model or (purpose, model), summed from `llm_calls`.

    Spend and tokens are sums of what metering stored. The two savings are calculations at
    today's prices in `config/llm.yaml`, against the same tokens sent live with no prompt cache:
    `cache_saving_usd` = cache-read tokens at (input − read price) minus the write premium paid
    (5-minute writes at write − input, one-hour writes at their own rate − input); a batched
    call's saving is scaled by the batch price fraction. `batch_saving_usd` = what batched calls
    would have cost at list price minus what they cost. Only a call the batch answered alone (a
    batch id and one attempt) claims either saving: a call that also went live (a grounding retry,
    or a result errored or not back by the deadline) mixes prices metering doesn't split, so it
    claims none, and the savings err low. Answer-cache hits are counted, not priced: they store no
    tokens. A saving is None when a model in the group has no price, or batched
    calls exist without a batch price fraction.
    """

    key: tuple[str, ...]
    calls: int
    cost_usd: float
    answer_cache_hits: int
    batch_calls: int
    prompt_tokens: int
    read_tokens: int
    cache_saving_usd: float | None
    batch_saving_usd: float | None

    @property
    def hit_rate(self) -> float | None:
        return self.read_tokens / self.prompt_tokens if self.prompt_tokens else None


@dataclass(frozen=True)
class _Cell:
    purpose: str
    model: str
    batched: bool  # has a batch id
    mixed: bool  # batched, but a live attempt was added (or no answer was used): claims no saving
    calls: int
    cost: float
    hits: int
    input_tokens: int
    read: int
    write: int
    write_1h: int


def _cache_saving(price: ModelPrice, c: _Cell) -> float | None:
    if price.cache_read_per_mtok is None or price.cache_write_per_mtok is None:
        return None if (c.read or c.write) else 0.0
    if c.write_1h and price.cache_write_1h_per_mtok is None:
        return None
    base = price.input_per_mtok
    saved = c.read * (base - price.cache_read_per_mtok)
    premium = (c.write - c.write_1h) * (price.cache_write_per_mtok - base)
    premium += c.write_1h * ((price.cache_write_1h_per_mtok or base) - base)
    return (saved - premium) / MTOK


def usage_groups(
    con: sqlite3.Connection,
    owner_id: str,
    now: datetime,
    *,
    by: Sequence[GroupBy],
    prices: Mapping[str, ModelPrice],
    batch_fraction: float | None,
) -> list[UsageGroup]:
    """The month's usage grouped by `by` (purpose, model or both, in that order), by cost."""
    rows = con.execute(
        "SELECT purpose, model, batch_id IS NOT NULL, batch_id IS NOT NULL AND attempts != 1,"
        " COUNT(*), COALESCE(SUM(cost_usd), 0),"
        " COALESCE(SUM(cache_hit), 0), COALESCE(SUM(input_tokens), 0),"
        " COALESCE(SUM(cache_read_tokens), 0), COALESCE(SUM(cache_write_tokens), 0),"
        " COALESCE(SUM(cache_write_1h_tokens), 0)"
        " FROM llm_calls WHERE owner_id = ? AND created_at >= ?"
        " GROUP BY 1, 2, 3, 4",
        (owner_id, iso(month_start(now))),
    ).fetchall()
    cells = [
        _Cell(
            str(r[0]),
            str(r[1]),
            bool(r[2]),
            bool(r[3]),
            int(r[4]),
            float(r[5]),
            int(r[6]),
            *map(int, r[7:]),
        )
        for r in rows
    ]
    groups: dict[tuple[str, ...], list[_Cell]] = {}
    for c in cells:
        key = tuple(c.purpose if g is GroupBy.PURPOSE else c.model for g in by)
        groups.setdefault(key, []).append(c)
    out = [_group(key, cs, prices, batch_fraction) for key, cs in groups.items()]
    return sorted(out, key=lambda g: (-g.cost_usd, g.key))


def _group(
    key: tuple[str, ...],
    cells: list[_Cell],
    prices: Mapping[str, ModelPrice],
    batch_fraction: float | None,
) -> UsageGroup:
    cache: float | None = 0.0
    batch: float | None = 0.0
    for c in cells:
        price = prices.get(c.model)
        saving = _cache_saving(price, c) if price is not None else None
        if c.mixed:
            continue  # claims no saving (see the class's note)
        if c.batched:
            if batch_fraction is None:
                saving, batch = None, None
            elif batch is not None:
                batch += c.cost / batch_fraction - c.cost
            if saving is not None and batch_fraction is not None:
                saving *= batch_fraction
        cache = None if cache is None or saving is None else cache + saving
    return UsageGroup(
        key=key,
        calls=sum(c.calls for c in cells),
        cost_usd=sum(c.cost for c in cells),
        answer_cache_hits=sum(c.hits for c in cells),
        batch_calls=sum(c.calls for c in cells if c.batched),
        prompt_tokens=sum(c.input_tokens + c.read + c.write for c in cells),
        read_tokens=sum(c.read for c in cells),
        cache_saving_usd=cache,
        batch_saving_usd=batch,
    )
