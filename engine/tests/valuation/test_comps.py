"""Comps (WT-25 step 2): the peer rule, the sector fallback, medians, percentiles, EXTREME_VALUE."""

from statistics import median

import duckdb
import pytest

from glint.contracts.api import CellNote
from glint.contracts.config import PeerConfig, load_valuation
from glint.contracts.enums import NoteCode
from glint.contracts.metrics import load_registry
from glint.contracts.valuation import CompsResponse
from glint.valuation.comps import Row, as_contract, build_comps, choose_peers, percentile, summarize

CFG = PeerConfig(min_peers=3, size_band=4, metrics=["pe_ttm", "fcf_yield"])
EXTREME = CellNote(code=NoteCode.EXTREME_VALUE, message="outside the usual range")


def row(
    n: int, *, sector: str = "Technology", sic: int | None = 7372, cap: float | None = 1e10,
    pe: float | None = 20.0, extreme: bool = False,
) -> Row:  # fmt: skip
    return Row(
        cik=f"{n:010d}", ticker=f"T{n:03d}", display_name=f"Co {n}", sector=sector, sic=sic,
        market_cap=cap, values={"pe_ttm": pe, "fcf_yield": 0.05},
        notes={"pe_ttm": EXTREME} if extreme else {},
    )  # fmt: skip


def test_peers_share_sector_sic_group_and_size_band() -> None:
    target = row(0)
    universe = [
        target,
        row(1, sic=7371),  # same group 737
        row(2, sic=7379, cap=3.9e10),
        row(3, sic=7370, cap=2.6e9),
        row(4, sic=7389),  # group 738
        row(5, sic=7372, cap=4.1e10),  # above the band
        row(6, sic=7372, cap=2.4e9),  # below it
        row(7, sic=7372, sector="Industrials"),
        row(8, sic=7372, cap=None),
    ]
    choice = choose_peers(target, universe, CFG)
    assert [p.ticker for p in choice.peers] == ["T002", "T001", "T003"], "largest first"
    assert choice.fallback is None
    assert "SIC group 737" in choice.rule and "3 peers" in choice.rule


def test_below_the_minimum_falls_back_to_the_sector_in_the_band() -> None:
    target = row(0)
    universe = [target, row(1), row(2, sic=3571), row(3, sic=3674), row(4, sic=3674, cap=1e12)]
    choice = choose_peers(target, universe, CFG)
    assert {p.ticker for p in choice.peers} == {"T001", "T002", "T003"}
    assert choice.fallback is not None and choice.fallback.code is NoteCode.SMALL_PEER_GROUP
    assert "Only 1 peer in SIC group 737" in choice.fallback.message
    assert (
        "whole Technology sector" in choice.fallback.message
        and "(3 companies)" in choice.fallback.message
    )


def test_no_market_cap_means_no_band() -> None:
    target = row(0, cap=None)
    choice = choose_peers(target, [target, row(1, cap=1e6), row(2, cap=1e13), row(3)], CFG)
    assert len(choice.peers) == 3 and "any size" in choice.rule


def test_extreme_values_leave_medians_and_are_listed() -> None:
    target = row(0, pe=15.0)
    peers = [row(1, pe=10.0), row(2, pe=30.0), row(3, pe=900.0, extreme=True), row(4, pe=None)]
    pe, fy = summarize(target, peers, ["pe_ttm", "fcf_yield"])
    assert pe.median == median([10.0, 30.0]) and pe.peer_count == 2
    assert pe.percentile == 0.5
    assert fy.peer_count == 4 and fy.median == 0.05 and fy.percentile == 0.5  # all tied
    listed = as_contract(peers, ["pe_ttm", "fcf_yield"])
    assert listed[2].excluded_from_medians == ["pe_ttm"] and listed[2].values["pe_ttm"] == 900.0
    assert all(p.excluded_from_medians == [] for i, p in enumerate(listed) if i != 2)


def test_company_without_a_value_keeps_its_reason() -> None:
    reason = CellNote(code=NoteCode.NEGATIVE_DENOMINATOR, message="earnings ≤ 0")
    target = Row(cik="0", ticker="T", display_name=None, sector="Technology", sic=7372,
                 market_cap=1e10, values={"pe_ttm": None}, notes={"pe_ttm": reason})  # fmt: skip
    (pe,) = summarize(target, [row(1)], ["pe_ttm"])
    assert pe.company_value is None and pe.percentile is None and pe.note == reason
    (none,) = summarize(row(0), [], ["pe_ttm"])
    assert (
        none.median is None and none.note is not None and none.note.code is NoteCode.MISSING_INPUT
    )


@pytest.mark.parametrize(
    ("value", "others", "expected"),
    [
        (5.0, [1.0, 2.0, 3.0, 4.0], 1.0),
        (0.0, [1.0, 2.0], 0.0),
        (2.0, [1.0, 2.0, 3.0], 0.5),
        (1.0, [], None),
    ],
)
def test_percentile_is_mid_rank(value: float, others: list[float], expected: float | None) -> None:
    assert percentile(value, others) == expected


def test_build_comps_on_the_synthetic_build(build: duckdb.DuckDBPyConnection) -> None:
    cfg = load_valuation().peers
    cik = build.execute(
        "SELECT cik FROM metrics_snapshot WHERE market_cap IS NOT NULL ORDER BY market_cap DESC LIMIT 1"
    ).fetchone()
    assert cik is not None
    r = build_comps(build.cursor(), cik[0], cfg, load_registry(treat_all_as_live=True), "syn")
    CompsResponse.model_validate(r.model_dump())
    assert [m.metric_id for m in r.metrics] == list(cfg.metrics)
    sector = build.execute("SELECT sector FROM metrics_snapshot WHERE cik = ?", [cik[0]]).fetchone()
    assert sector is not None
    peer_sectors = {
        s for (s,) in build.execute(
            "SELECT DISTINCT sector FROM metrics_snapshot WHERE list_contains(?, cik)",
            [[p.cik for p in r.peers]],
        ).fetchall()
    }  # fmt: skip
    assert peer_sectors <= {sector[0]} and cik[0] not in {p.cik for p in r.peers}
    assert r.inputs[0].name == "market_cap" and {i.name for i in r.inputs[1:]} == set(cfg.metrics)
    assert all(m.peer_count <= len(r.peers) for m in r.metrics)
