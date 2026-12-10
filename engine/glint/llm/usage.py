"""Month-to-date model spend against the budget: `glint llm usage` and `GET /api/usage`.

Every number is a sum over `llm_calls` (the rows metering writes) or a value from config; nothing
here estimates. The month is the UTC calendar month, the same window the budget enforces.
"""

import sqlite3
from dataclasses import dataclass
from datetime import datetime

from glint.contracts.llm import UsageByPurpose, UsageResponse
from glint.llm.budget import iso, month_start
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
