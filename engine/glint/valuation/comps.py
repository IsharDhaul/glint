"""Comparable companies (WT-25 step 2): peers, medians and the company's percentile.

Peer rule: companies in the default universe, in the same Glint sector and the same SIC industry
group (the first three SIC digits), with a market cap within [1/x, x] of the company's
(`peers.size_band`). Below `peers.min_peers`, the SIC group is dropped: the whole sector within
the same size band, with SMALL_PEER_GROUP saying so. Values are the build's metrics; a peer's
value flagged EXTREME_VALUE is left out of that metric's median and percentile, and listed.

The pure part (`choose_peers`, `summarize`) takes plain rows, so it's tested without a build.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from statistics import median

import duckdb

from glint.contracts.api import CellNote
from glint.contracts.config import PeerConfig
from glint.contracts.enums import NoteCode, Unit
from glint.contracts.metrics import MetricRegistry
from glint.contracts.valuation import CompsMetric, CompsPeer, CompsResponse, ValuationInput
from glint.quality.coverage import universe_params

SIC_GROUP_DIVISOR = 10  # 7372 → 737: the SIC industry group (three digits)


@dataclass(frozen=True)
class Row:
    """One company of the default universe, with the metrics comps reads."""

    cik: str
    ticker: str
    display_name: str | None
    sector: str
    sic: int | None
    market_cap: float | None
    values: dict[str, float | None]
    notes: dict[str, CellNote]  # metric id → its build note, if any

    @property
    def sic_group(self) -> int | None:
        return None if self.sic is None else self.sic // SIC_GROUP_DIVISOR

    def extreme(self, metric_id: str) -> bool:
        note = self.notes.get(metric_id)
        return note is not None and note.code is NoteCode.EXTREME_VALUE


@dataclass(frozen=True)
class PeerChoice:
    peers: list[Row]
    rule: str
    fallback: CellNote | None


def _band(target: Row, band: float) -> tuple[float, float] | None:
    if target.market_cap is None or target.market_cap <= 0:
        return None
    return target.market_cap / band, target.market_cap * band


def _usd(x: float) -> str:
    for size, suffix in ((1e12, "T"), (1e9, "B"), (1e6, "M")):
        if abs(x) >= size:
            return f"${x / size:,.1f}{suffix}"
    return f"${x:,.0f}"


def _largest_first(r: Row) -> tuple[float, str]:
    return -(r.market_cap or 0.0), r.ticker


def choose_peers(target: Row, universe: Sequence[Row], cfg: PeerConfig) -> PeerChoice:
    """Peers for `target` by the rule above, largest first (ties by ticker)."""
    if cfg.min_peers is None or cfg.size_band is None:
        raise ValueError("config/valuation.yaml: peers.min_peers and peers.size_band must be set")
    band = _band(target, cfg.size_band)
    if band is None:
        lo, hi = float("-inf"), float("inf")  # no market cap: the band can't apply
        band_words = "any size (the company has no market cap)"
    else:
        lo, hi = band
        band_words = (
            f"market cap {_usd(lo)}–{_usd(hi)} (1/{cfg.size_band:g}× to {cfg.size_band:g}×)"
        )
    in_sector = [
        r
        for r in universe
        if r.cik != target.cik
        and r.sector == target.sector
        and (band is None or (r.market_cap is not None and lo <= r.market_cap <= hi))
    ]
    group = target.sic_group
    same_group = [r for r in in_sector if group is not None and r.sic_group == group]
    if len(same_group) >= cfg.min_peers:
        rule = f"{target.sector}, SIC group {group:03d}, {band_words}: {len(same_group)} peers"
        return PeerChoice(sorted(same_group, key=_largest_first), rule, None)
    where = f"SIC group {group:03d}" if group is not None else "no SIC code"
    n = len(same_group)
    fallback = CellNote(
        code=NoteCode.SMALL_PEER_GROUP,
        message=f"Only {n} peer{'' if n == 1 else 's'} in {where} within the size band (minimum "
        f"{cfg.min_peers}): compared with the whole {target.sector} sector in the same band "
        f"({len(in_sector)} companies)",
    )
    rule = f"{target.sector} (whole sector), {band_words}: {len(in_sector)} peers"
    return PeerChoice(sorted(in_sector, key=_largest_first), rule, fallback)


def percentile(value: float, others: Sequence[float]) -> float | None:
    """The share of `others` below `value`, counting ties as half (mid-rank), 0–1."""
    if not others:
        return None
    below = sum(1 for x in others if x < value)
    ties = sum(1 for x in others if x == value)
    return (below + 0.5 * ties) / len(others)


def summarize(target: Row, peers: Sequence[Row], metric_ids: Sequence[str]) -> list[CompsMetric]:
    """Median and the company's percentile per metric, over peers with a value that isn't
    EXTREME_VALUE. A company without a value keeps its own build note."""
    out: list[CompsMetric] = []
    for m in metric_ids:
        used = [v for r in peers if (v := r.values.get(m)) is not None and not r.extreme(m)]
        own = target.values.get(m)
        note = target.notes.get(m)
        if not used:
            note = note or CellNote(
                code=NoteCode.MISSING_INPUT, message=f"{m}: no peer has a usable value"
            )
        out.append(
            CompsMetric(
                metric_id=m,
                company_value=own,
                median=median(used) if used else None,
                percentile=percentile(own, used) if own is not None else None,
                peer_count=len(used),
                note=note,
            )
        )
    return out


def as_contract(peers: Sequence[Row], metric_ids: Sequence[str]) -> list[CompsPeer]:
    return [
        CompsPeer(
            ticker=r.ticker,
            cik=r.cik,
            display_name=r.display_name,
            values={m: r.values.get(m) for m in metric_ids},
            excluded_from_medians=[m for m in metric_ids if r.extreme(m)],
        )
        for r in peers
    ]


def read_universe(cur: duckdb.DuckDBPyConnection, metric_ids: Sequence[str]) -> list[Row]:
    """The default universe from the build, with each metric's value and note."""
    cols = ", ".join(f's."{m}"' for m in metric_ids)
    rows = cur.execute(
        f"SELECT s.cik, s.ticker, c.display_name, s.sector, c.sic, s.market_cap, {cols}"
        " FROM metrics_snapshot s JOIN companies c USING (cik)"
        " WHERE list_contains($exchanges, s.exchange) AND list_contains($kinds, s.kind)"
        " AND s.has_facts ORDER BY s.cik",
        universe_params(),
    ).fetchall()
    notes: dict[str, dict[str, CellNote]] = {}
    for cik, metric_id, code, message in cur.execute(
        "SELECT cik, metric_id, code, message FROM metric_notes WHERE list_contains(?, metric_id)",
        [list(metric_ids)],
    ).fetchall():
        notes.setdefault(cik, {})[metric_id] = CellNote(code=NoteCode(code), message=message)
    return [
        Row(
            cik=r[0],
            ticker=r[1],
            display_name=r[2],
            sector=r[3],
            sic=r[4],
            market_cap=r[5],
            values=dict(zip(metric_ids, r[6:], strict=True)),
            notes=notes.get(r[0], {}),
        )
        for r in rows
    ]


def read_target(cur: duckdb.DuckDBPyConnection, cik: str, metric_ids: Sequence[str]) -> Row | None:
    """The company itself, even outside the default universe (it then has no peers of its own
    kind, but its sector still does)."""
    cols = ", ".join(f's."{m}"' for m in metric_ids)
    r = cur.execute(
        f"SELECT s.cik, s.ticker, c.display_name, s.sector, c.sic, s.market_cap, {cols}"
        " FROM metrics_snapshot s JOIN companies c USING (cik) WHERE s.cik = ?",
        [cik],
    ).fetchone()
    if r is None:
        return None
    notes = {
        m: CellNote(code=NoteCode(code), message=msg)
        for m, code, msg in cur.execute(
            "SELECT metric_id, code, message FROM metric_notes WHERE cik = ?", [cik]
        ).fetchall()
    }
    return Row(
        cik=r[0], ticker=r[1], display_name=r[2], sector=r[3], sic=r[4], market_cap=r[5],
        values=dict(zip(metric_ids, r[6:], strict=True)), notes=notes,
    )  # fmt: skip


def comps_inputs(
    target: Row,
    as_of: date | None,
    price_date: date | None,
    metric_ids: Sequence[str],
    registry: MetricRegistry,
) -> list[ValuationInput]:
    """What comps read for the company itself: its market cap (the size band, at the price date)
    and its metrics (at the build's fundamentals date)."""

    def one(m: str, value: float | None, period: date | None = as_of) -> ValuationInput:
        d = registry.get(m)
        return ValuationInput(
            name=m, value=value, unit=d.unit if d else Unit.X,
            source=f"metric {m}: {d.definition}" if d else f"metric {m}",
            period_end=period, accession=None, note=target.notes.get(m),
        )  # fmt: skip

    return [one("market_cap", target.market_cap, price_date)] + [
        one(m, target.values.get(m)) for m in metric_ids
    ]


def build_comps(
    cur: duckdb.DuckDBPyConnection,
    cik: str,
    cfg: PeerConfig,
    registry: MetricRegistry,
    build_id: str | None,
) -> CompsResponse:
    """Comps for one company from the build: peers, medians, percentiles and the inputs used."""
    metric_ids = list(cfg.metrics)
    target = read_target(cur, cik, metric_ids)
    if target is None:
        raise KeyError(cik)
    choice = choose_peers(target, read_universe(cur, metric_ids), cfg)
    row = cur.execute(
        "SELECT as_of_fundamentals, as_of_prices FROM metrics_snapshot WHERE cik = ?", [cik]
    ).fetchone()
    as_of, price_date = row if row else (None, None)
    return CompsResponse(
        build_id=build_id,
        ticker=target.ticker,
        peer_rule=choice.rule,
        fallback=choice.fallback,
        peers=as_contract(choice.peers, metric_ids),
        metrics=summarize(target, choice.peers, metric_ids),
        inputs=comps_inputs(target, as_of, price_date, metric_ids, registry),
    )
