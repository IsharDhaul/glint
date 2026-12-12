"""The paper fund's tools: its state, its mandate and its ledger (CHAT.md §4).

All three read `user.sqlite` on a connection that can't write, through the fund's own readers
(`fund.views`, `fund.mandate`, `fund.ledger.events`). None of them opens the agent room or a
gateway: the chat describes the fund and never decides for it (principle 5).
"""

from typing import Any

from pydantic import Field

from glint.api.build import Build
from glint.contracts.api import CellNote
from glint.contracts.enums import ChatFigureSource, Unit
from glint.fund import ledger as ledgers
from glint.fund import mandate as mandates
from glint.fund import store, views
from glint.fund.prices import PriceBook
from glint.llm import format as fmt
from glint.nebula.tools.base import (
    Printer,
    Tool,
    ToolContext,
    ToolInput,
    ToolOutput,
    count_words,
    failed,
    null_text,
)

NO_FUND = (
    "There is no paper fund yet. Starting one is the person's action on the fund page; "
    "nothing here can start it."
)
MAX_EVENTS = 50
"""The most ledger events one call prints. Plumbing: it bounds a result's length."""
MAX_FIELD_CHARS = 300
"""A ledger field longer than this is left out of the list (a whole turn's text). Plumbing."""


class FundInput(ToolInput):
    pass


def _prices(build: Build) -> PriceBook:
    return build.cached("fund_prices", lambda b: PriceBook.from_build(b.cursor(), b.build_id))


def fund_state(ctx: ToolContext, i: FundInput) -> ToolOutput:
    prices = _prices(ctx.build)
    with ctx.user() as con:
        f = store.current(con, ctx.owner_id)
        if f is None:
            return ToolOutput(text=NO_FUND, summary="no fund yet", view={"fund": None})
        fund = store.as_contract(con, ctx.owner_id, f)
        summary = views.summary(con, ctx.owner_id, f)
        session, positions, cash = (
            views.positions(con, ctx.owner_id, f, prices) if prices.calendar else (None, [], 0.0)
        )
    p = Printer(ctx.ids)
    p.line(
        f"The paper fund “{fund.name}”: no real money. Started {fund.inception.isoformat()}; "
        f"mode {fund.mode.value} (who approves a trade); mandate version {fund.mandate_version}."
    )
    p.line("Its returns are price returns: dividends are not counted.")

    def money(
        label: str, value: float | None, note: CellNote | None = None, *, dated: bool = True
    ) -> None:
        p.add(
            label,
            null_text(note) if value is None else fmt.format_usd(value),
            value=value,
            unit=Unit.USD,
            source=ChatFigureSource.FUND,
            period_end=summary.session if dated else None,
            note=note if value is None else None,
        )

    def share(label: str, key: str, value: float | None) -> None:
        note = summary.notes.get(key)
        p.add(
            label,
            null_text(note) if value is None else fmt.format_frac(value),
            value=value,
            unit=Unit.FRAC,
            source=ChatFigureSource.FUND,
            period_end=summary.session,
            note=note if value is None else None,
        )

    money("Starting capital", fund.starting_capital, dated=False)
    money("Net asset value", summary.nav, summary.notes.get("nav"))
    money("Cash", summary.cash, summary.notes.get("cash"))
    share("Cash as a share of the fund", "cash_weight", summary.cash_weight)
    share("Return since inception", "return_since_inception", summary.return_since_inception)
    share(
        "Benchmark (SPY) return over the same sessions",
        "spy_return_since_inception",
        summary.spy_return_since_inception,
    )
    share("Drawdown from the fund's high", "drawdown", summary.drawdown)
    share("Worst drawdown since inception", "max_drawdown", summary.max_drawdown)
    share("Volatility, annualized", "volatility", summary.volatility)
    beta_note = summary.notes.get("beta")
    p.add(
        "Beta against SPY",
        null_text(beta_note) if summary.beta is None else fmt.format_score(summary.beta),
        value=summary.beta,
        unit=Unit.SCORE,
        source=ChatFigureSource.FUND,
        period_end=summary.session,
        note=beta_note if summary.beta is None else None,
    )
    p.line()
    if not prices.calendar:
        p.line("Positions can't be marked: this build has no benchmark bars.")
    elif not positions:
        p.line(f"No positions: the fund holds cash only ({fmt.format_usd(cash)}).")
    else:
        when = session.isoformat() if session else "no session"
        p.line(f"Positions at the session of {when}:")
        for pos in positions:
            sector = pos.sector.value if pos.sector else "no sector recorded"
            p.line(f"{pos.ticker} ({sector}; {fmt.format_count(pos.quantity)} shares):")
            weight_note = pos.notes.get("weight")
            p.add(
                f"{pos.ticker} weight in the fund",
                null_text(weight_note) if pos.weight is None else fmt.format_frac(pos.weight),
                value=pos.weight,
                unit=Unit.FRAC,
                source=ChatFigureSource.FUND,
                ticker=pos.ticker,
                period_end=pos.close_date,
                note=weight_note if pos.weight is None else None,
                extra="stopped trading: held at its last close" if pos.frozen else "",
            )
            value_note = pos.notes.get("value")
            p.add(
                f"{pos.ticker} position value",
                null_text(value_note) if pos.value is None else fmt.format_usd(pos.value),
                value=pos.value,
                unit=Unit.USD,
                source=ChatFigureSource.FUND,
                ticker=pos.ticker,
                period_end=pos.close_date,
                note=value_note if pos.value is None else None,
            )
            p.add(
                f"{pos.ticker} cost",
                fmt.format_usd(pos.cost_basis),
                value=pos.cost_basis,
                unit=Unit.USD,
                source=ChatFigureSource.FUND,
                ticker=pos.ticker,
            )
    return p.output(
        f"{count_words(len(positions), 'position')}, {count_words(len(p.figures), 'figure')}",
        view={"fund": fund.name, "href": "/fund", "tickers": [x.ticker for x in positions]},
    )


def mandate(ctx: ToolContext, i: FundInput) -> ToolOutput:
    with ctx.user() as con:
        try:
            fund_id = mandates.current_fund_id(con, ctx.owner_id)
            current = mandates.current_mandate(con, ctx.owner_id, fund_id)
        except mandates.NoFundError:
            return ToolOutput(text=NO_FUND, summary="no fund yet", view={"mandate": None})
        except mandates.MandateError as exc:
            return failed(f"The fund's mandate can't be read: {exc.message}")
    limits = current.limits
    p = Printer(ctx.ids)
    p.line(
        f"The paper fund's mandate, version {current.version}, in force since "
        f"{current.created_at.date().isoformat()}. These limits are enforced by code on every "
        "proposal and again at every decision; no agent, prompt or setting overrides them. "
        "Describe them; whether a trade fits is decided in the agent room, not here."
    )

    def limit(label: str, text: str, value: float | bool | None, unit: Unit) -> None:
        p.add(label, text, value=value, unit=unit, source=ChatFigureSource.FUND)

    limit(
        "Largest weight in one name",
        fmt.format_frac(limits.single_name_max),
        limits.single_name_max,
        Unit.FRAC,
    )
    limit(
        "Largest weight in one sector",
        fmt.format_frac(limits.sector_max),
        limits.sector_max,
        Unit.FRAC,
    )
    limit("Smallest cash weight", fmt.format_frac(limits.cash_floor), limits.cash_floor, Unit.FRAC)
    limit(
        "Largest order, as a share of three-month average daily dollar volume",
        fmt.format_frac(limits.order_max_adv_fraction),
        limits.order_max_adv_fraction,
        Unit.FRAC,
    )
    limit(
        "Most that may be traded in a session, against the fund's value",
        fmt.format_frac(limits.daily_turnover_max),
        limits.daily_turnover_max,
        Unit.FRAC,
    )
    limit(
        "Drawdown at which no new position may be opened",
        fmt.format_frac(limits.drawdown_brake),
        limits.drawdown_brake,
        Unit.FRAC,
    )
    p.line(f"Short positions allowed: {fmt.format_bool(limits.allow_shorts)}.")
    stale = limits.stale_price_max_sessions
    p.line(
        "No trading on a close older than: "
        + ("not set" if stale is None else count_words(stale, "session"))
        + "."
    )
    p.line(
        f"Paper trading costs: slippage of {fmt.format_count(limits.slippage_bps)} bps and a "
        f"commission of {fmt.format_usd(limits.commission_per_order)} an order."
    )
    return p.output(
        f"version {current.version}, {count_words(len(p.figures), 'limit')}",
        view={"version": current.version, "href": "/fund"},
    )


class LedgerInput(ToolInput):
    tail: int = Field(description="How many of the latest events to print, one to fifty")


def _words(payload: dict[str, Any]) -> str:
    """A ledger payload's text fields, with a code such as THESIS_INTACT written as words. Its
    numbers are left out: they are raw (a weight as a fraction, a price unrounded) and the fund
    page shows them formatted, so printing them here would put figures in front of the model
    that no page shows that way."""
    parts: list[str] = []
    for key, value in sorted(payload.items()):
        if not isinstance(value, str) or not value or len(value) > MAX_FIELD_CHARS:
            continue
        if key == "cik" or key.endswith("_id"):
            continue
        text = value.replace("_", " ").lower() if value.isupper() and "_" in value else value
        parts.append(f"{key.replace('_', ' ')}: {text}")
    return "; ".join(parts)


def ledger(ctx: ToolContext, i: LedgerInput) -> ToolOutput:
    tail = max(1, min(i.tail, MAX_EVENTS))
    with ctx.user() as con:
        f = store.current(con, ctx.owner_id)
        if f is None:
            return ToolOutput(text=NO_FUND, summary="no fund yet", view={"events": 0})
        events = ledgers.events(con, ctx.owner_id, f.id, tail=tail)
        check = ledgers.verify_fund(con, ctx.owner_id, f.id)
    lines = [
        "The paper fund's ledger: an append-only record, each event hashed onto the one before. "
        + (
            f"The chain verifies over all {fmt.format_count(check.checked)} events."
            if check.ok
            else f"The chain does NOT verify (first bad event {check.first_bad_seq}): say so."
        ),
        f"The latest {count_words(len(events), 'event')}, oldest first. Amounts are on the fund "
        "page (fund_state prints the fund's figures); this lists what happened and why.",
    ]
    for e in events:
        when = e.session.isoformat() if e.session else e.created_at.date().isoformat()
        kind = e.event_type.value.replace("_", " ")
        words = _words(e.payload)
        lines.append(
            f"- Event {fmt.format_count(e.seq)}, {when}, {kind}" + (f": {words}" if words else "")
        )
    return ToolOutput(
        text="\n".join(lines),
        summary=count_words(len(events), "event")
        + ("" if check.ok else "; the chain does not verify"),
        view={"events": len(events), "chain_verified": check.ok, "href": "/fund"},
    )


TOOLS: tuple[Tool, ...] = (
    Tool(
        "fund_state",
        "The paper fund as it stands: its value, cash, return against its benchmark, drawdown, "
        "volatility and beta, and each position with its weight, value and cost. Paper only: "
        "no real money. Use it for questions about what the fund holds or how it has done. "
        "It describes the fund and decides nothing.",
        FundInput,
        fund_state,
        lambda i: "Reading the fund’s positions",
    ),
    Tool(
        "mandate",
        "The paper fund's written mandate: the hard limits code enforces on every trade "
        "(largest weight in one name and one sector, the cash floor, order size against "
        "liquidity, turnover, the drawdown brake, shorts). Use it for questions about what the "
        "fund may do, or about concentration against its limits.",
        FundInput,
        mandate,
        lambda i: "Reading the mandate",
    ),
    Tool(
        "ledger",
        "The latest events in the paper fund's append-only ledger (proposals, limit checks, "
        "decisions, orders, fills, reviews), oldest first, with what each says in words and "
        "whether the hash chain verifies. Use it for questions about what the fund did and why.",
        LedgerInput,
        ledger,
        lambda i: "Reading the fund’s ledger",
    ),
)
