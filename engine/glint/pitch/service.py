"""A pitch from a research report (WT-32): which of the report's claims go on which slide, and
the size the mandate allows.

A pitch is an export of the report's digest (PLAN.md D13): it holds claim ids, never numbers of
its own, so a pitch and its report can't disagree. Sizing comes from the fund's limit checker,
never a model (principle 11). `make_pitch` makes the *plain* pitch: every section has its claims
and no prose (`text` null, `prompt_version` null). `write_pitch` (WT-54) makes the same pitch and
asks the model for the words of five sections through the gateway (`pitch.writer`); a section
whose words fail grounding twice, or resolve to no claim, keeps its figures and no words, and the
result says why.
"""

import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime

import orjson

from glint.agents import inputs
from glint.contracts.enums import Direction
from glint.contracts.pitch import Pitch, PitchSection, PitchSizing, PitchSummary
from glint.contracts.research import ResearchReport
from glint.core.errors import GlintError
from glint.fund import store as funds
from glint.fund.mandate import MandateError
from glint.fund.prices import PriceBook
from glint.llm.client import Gateway
from glint.llm.grounding import TickerResolver
from glint.pitch.deck import section_figures
from glint.pitch.writer import NOT_REQUESTED, WRITTEN, Writing, write_sections
from glint.research.store import get_digest, get_report
from glint.user.db import new_id


class PitchError(GlintError):
    code = "PITCH_ERROR"


# Which claims each slide shows, by claim key. A list, not a threshold: it picks what to show,
# never what is true. Order within a slide is the report's own claim order.
THESIS = (
    "revenue_growth_yoy",
    "revenue_cagr_3y",
    "gross_margin",
    "operating_margin",
    "fcf_margin",
    "fcf_growth_yoy",
    "roic",
    "roe",
)
REVENUE = "revenue_ttm"
PRICE = ("price", "market_cap", "pe_ttm", "ev_ebit", "ev_sales", "fcf_yield")
BALANCE = ("net_debt_to_ebitda", "interest_coverage", "current_ratio", "share_count_change_yoy",
           "sbc_to_revenue", "accruals_ratio", "cash_conversion")  # fmt: skip

SECTIONS: tuple[tuple[str, str], ...] = (
    ("thesis", "Thesis"),
    ("variant_view", "Variant view"),
    ("valuation", "Valuation"),
    ("catalysts", "Catalysts"),
    ("risks", "Risks"),
    ("change_our_mind", "What would change our mind"),
    ("sizing", "Sizing"),
)


def _belongs(key: str, section: str) -> bool:
    kind, _, rest = key.partition(".")
    name = rest.split(".")[0]
    if section == "thesis":  # the headline metrics, and revenue by fiscal year for the exhibit
        return (kind == "metric" and name in THESIS) or (kind == "history" and name == REVENUE)
    if section == "variant_view":
        return kind == "comps"
    if section == "valuation":
        return kind == "dcf" or (kind == "metric" and name in PRICE)
    if section == "catalysts":
        return kind == "catalyst"
    if section == "risks":
        return kind == "flag" or (kind == "metric" and name in BALANCE)
    return False


def sections(report: ResearchReport) -> list[PitchSection]:
    """Every section with the report's claims that belong on it, and no prose."""
    return [
        PitchSection(
            key=key,
            title=title,
            text=None,
            claim_ids=[c.id for c in report.claims if _belongs(c.key, key)],
        )
        for key, title in SECTIONS
    ]


def sizing(
    con: sqlite3.Connection, owner_id: str, prices: PriceBook | None, ticker: str,
    direction: Direction,
) -> PitchSizing | None:  # fmt: skip
    """The largest weight every limit allows now, from the limit checker. None without a fund or
    without a price for the ticker: there is nothing to check a size against."""
    fund = funds.current(con, owner_id)
    if fund is None or prices is None or not prices.calendar:
        return None
    try:
        state = inputs.fund_state(con, owner_id, fund, prices, session=prices.latest, ticker=ticker)
        check = inputs.headroom(state, ticker, prices.company(ticker).sector)
    except (MandateError, ValueError, KeyError):
        return None
    shorts = state.mandate.limits.allow_shorts
    can_act = direction is Direction.LONG or shorts
    return PitchSizing(
        max_size=check.max_size if can_act else 0.0,
        mandate_version=check.mandate_version,
        fund_can_act=can_act,
    )


def make_pitch(
    con: sqlite3.Connection,
    owner_id: str,
    report_id: str,
    direction: Direction,
    *,
    prices: PriceBook | None,
    clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    make_id: Callable[[], str] = new_id,
) -> Pitch:
    """Make and store a plain pitch from a stored report. Pitches are insert-only versions."""
    report = get_report(con, owner_id, report_id)
    if report is None:
        raise PitchError(f"no research report {report_id!r}")
    pitch = Pitch(
        id=make_id(), report_id=report.id, ticker=report.ticker, direction=direction,
        sections=[
            s.model_copy(update={"note": NOT_REQUESTED}) if s.key in WRITTEN else s
            for s in sections(report)
        ],
        sizing=sizing(con, owner_id, prices, report.ticker, direction),
        prompt_version=None, created_at=clock(),
    )  # fmt: skip
    _store(con, owner_id, pitch)
    return pitch


@dataclass(frozen=True)
class WrittenPitch:
    pitch: Pitch
    writing: Writing  # each written section's words or why it has none; cost; completions


def write_pitch(
    con: sqlite3.Connection,
    owner_id: str,
    report_id: str,
    direction: Direction,
    *,
    prices: PriceBook | None,
    gateway: Gateway,
    tickers: TickerResolver | None,
    run_id: str | None = None,
    clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    make_id: Callable[[], str] = new_id,
) -> WrittenPitch:
    """Make and store a pitch whose sections have words where the model's pass every check.

    The model calls run before anything is written, under one run id (the pitch's unless one is
    given), so the $1.00 run cap bounds one pitch. `prompt_version` is set when any section
    reached the model or the answer cache; without a key it stays null: the plain pitch."""
    report = get_report(con, owner_id, report_id)
    digest = get_digest(con, owner_id, report_id)
    if report is None or digest is None:
        raise PitchError(f"no research report {report_id!r}")
    pitch_id = make_id()
    plain = sections(report)
    writing = write_sections(
        gateway, digest, plain, section_figures(plain, report, digest), direction,
        run_id=run_id or pitch_id, pitch_id=pitch_id, tickers=tickers,
    )  # fmt: skip
    pitch = Pitch(
        id=pitch_id, report_id=report.id, ticker=report.ticker, direction=direction,
        sections=[
            s.model_copy(update={"text": writing.text(s.key), "note": writing.note(s.key)})
            for s in plain
        ],
        sizing=sizing(con, owner_id, prices, report.ticker, direction),
        prompt_version=writing.prompt_version, created_at=clock(),
    )  # fmt: skip
    _store(con, owner_id, pitch)
    return WrittenPitch(pitch, writing)


def _store(con: sqlite3.Connection, owner_id: str, pitch: Pitch) -> None:
    con.execute(
        "INSERT INTO pitches (id, owner_id, report_id, ticker, direction, content_json,"
        " sizing_json, prompt_version, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            pitch.id, owner_id, pitch.report_id, pitch.ticker, pitch.direction.value,
            orjson.dumps([s.model_dump(mode="json") for s in pitch.sections]).decode(),
            orjson.dumps(pitch.sizing.model_dump(mode="json") if pitch.sizing else None).decode(),
            pitch.prompt_version, pitch.created_at.isoformat(),
        ),
    )  # fmt: skip
    con.commit()


def _pitch(row: sqlite3.Row) -> Pitch:
    size = orjson.loads(row["sizing_json"])
    return Pitch(
        id=row["id"], report_id=row["report_id"], ticker=row["ticker"],
        direction=Direction(row["direction"]),
        sections=[PitchSection.model_validate(s) for s in orjson.loads(row["content_json"])],
        sizing=None if size is None else PitchSizing.model_validate(size),
        prompt_version=row["prompt_version"],
        created_at=datetime.fromisoformat(row["created_at"]),
    )  # fmt: skip


def get_pitch(con: sqlite3.Connection, owner_id: str, pitch_id: str) -> Pitch | None:
    row = con.execute(
        "SELECT * FROM pitches WHERE owner_id = ? AND id = ?", (owner_id, pitch_id)
    ).fetchone()
    return None if row is None else _pitch(row)


def list_pitches(con: sqlite3.Connection, owner_id: str) -> list[PitchSummary]:
    """Every pitch, newest first."""
    rows = con.execute(
        "SELECT id, report_id, ticker, direction, created_at FROM pitches WHERE owner_id = ?"
        " ORDER BY created_at DESC, id DESC",
        (owner_id,),
    ).fetchall()
    return [
        PitchSummary(
            id=r["id"],
            report_id=r["report_id"],
            ticker=r["ticker"],
            direction=Direction(r["direction"]),
            created_at=datetime.fromisoformat(r["created_at"]),
        )
        for r in rows
    ]
