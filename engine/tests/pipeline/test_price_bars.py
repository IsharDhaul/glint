"""WT-20: the price_bars stage copies raw bars and netted splits into the build unchanged."""

from datetime import date, timedelta
from pathlib import Path

import duckdb
import polars as pl
import pytest
from pydantic import ValidationError

from glint.contracts.pipeline import BuildContext, StageResult, StageStatus
from glint.core.paths import Paths
from glint.core.settings import Settings
from glint.ingest.prices.models import Bar, Split
from glint.ingest.prices.store import PriceStore
from glint.ingest.prices.ticker_changes import TickerChange
from glint.pipeline.price_bars import PricesConfig, bars_for_build, load_prices_config
from glint.pipeline.stages import PriceBars, connect_build, init_build_tables

AS_OF = date(2026, 11, 20)
RENAME = [
    TickerChange(
        cik="0001077428", old="TCBI", new="TXCP", effective=date(2026, 11, 9),
        name="Texas Capital", evidence="fixture", added=date(2026, 11, 10),
    )
]  # fmt: skip


def weekdays(end: date, n: int) -> list[date]:
    out: list[date] = []
    day = end
    while len(out) < n:
        if day.weekday() < 5:
            out.append(day)
        day -= timedelta(days=1)
    return out[::-1]


def fixture_bar(ticker: str, day: date) -> Bar:
    """Distinct, awkward values per ticker and day (cents and sub-cents, nulls) so a copy that
    reorders, rounds or shifts anything fails."""
    k = sum(map(ord, ticker)) + day.toordinal() % 997
    close = 100 + (k % 4_000) / 100 + 0.0037
    vwap = None if day.day == 13 else close - 0.011
    return Bar(ticker, day, close - 0.5, close + 1.25, close - 1.75, close, 1_000.0 + k, vwap)


@pytest.fixture
def raw(settings: Settings) -> tuple[Paths, list[date]]:
    """A raw store: 300 sessions for ADBE, SPY, GOOGL, GOOG and ZZZZ; TCBI renamed TXCP; two
    sessions after AS_OF (newer than the build's price as-of); splits with same-day legs."""
    paths = Paths.from_settings(settings)
    store = PriceStore(paths, ticker_changes=RENAME)
    days = weekdays(AS_OF + timedelta(days=4), 302)
    with store.writer():
        for d in days:
            renamed = "TCBI" if d < date(2026, 11, 9) else "TXCP"
            tickers = ["ADBE", "SPY", "GOOGL", "GOOG", "ZZZZ", renamed]
            store.write_day(d, [fixture_bar(t, d) for t in tickers], source="fixture")
        store.merge_splits(
            [
                Split("GOOGL", date(2026, 7, 15), 1.0, 20.0, "forward_split"),
                # An odd-lot pair on one day nets to a ratio of 1 (store.net_same_day).
                Split("ADBE", date(2026, 3, 2), 3_000.0, 1.0, "reverse_split"),
                Split("ADBE", date(2026, 3, 2), 1.0, 3_000.0, "forward_split"),
                Split("ADBE", date(2026, 9, 1), 1.0, 2.0, "forward_split"),
                Split("ADBE", AS_OF + timedelta(days=24), 1.0, 4.0, "forward_split"),  # later
                Split("TCBI", date(2026, 6, 1), 1.0, 3.0, "forward_split"),  # before the rename
                Split("ZZZZ", date(2026, 6, 1), 1.0, 5.0, "forward_split"),  # not copied
            ]
        )
    return paths, days


def build_ctx(
    settings: Settings,
    paths: Paths,
    *,
    as_of: date | None = AS_OF,
    build_id: str = "20261121T091500Z",
) -> BuildContext:
    ctx = BuildContext(build_id, settings, paths, paths.build_db(build_id))
    ctx.build_db.parent.mkdir(parents=True, exist_ok=True)
    with connect_build(ctx) as con:
        init_build_tables(con)
        con.executemany(
            "INSERT INTO companies (cik, name, tickers, primary_ticker, sector, kind,"
            " is_foreign_filer, is_reit, has_facts, nt_filing_12m, fy_end_changed)"
            " VALUES (?, ?, ?, ?, 'Technology', 'operating', false, false, true, false, false)",
            [
                ["0000796343", "ADOBE INC.", ["ADBE"], "ADBE"],
                ["0001652044", "Alphabet Inc.", ["GOOGL", "GOOG"], "GOOGL"],
                ["0001077428", "Texas Capital", ["TXCP"], "TXCP"],
            ],
        )
        if as_of is not None:  # price_stats as the stage before this one leaves it
            con.execute(
                "INSERT INTO price_stats (ticker, as_of, history_days) VALUES ('ADBE', ?, 300)",
                [as_of],
            )
    return ctx


def run_stage(ctx: BuildContext, store: PriceStore, monkeypatch: pytest.MonkeyPatch) -> StageResult:
    """Run the real stage against `store`'s files, with `store`'s ticker changes (not config's)
    unless the stage narrows them, as it does to the build's as-of."""

    def same_store(paths: Paths, ticker_changes: list[TickerChange] | None = None) -> PriceStore:
        return PriceStore(paths, store.ticker_changes if ticker_changes is None else ticker_changes)

    monkeypatch.setattr("glint.pipeline.stages.PriceStore", same_store)
    return PriceBars().run(ctx)


def read(db: Path, sql: str) -> pl.DataFrame:
    with duckdb.connect(str(db), read_only=True) as con:
        cur = con.execute(sql)
        names = [d[0] for d in cur.description]
        return pl.DataFrame(cur.fetchall(), schema=names, orient="row", infer_schema_length=None)


def test_config_has_spy_and_rejects_bad_lists(tmp_path: Path) -> None:
    assert load_prices_config().benchmarks == ("SPY",)
    assert PricesConfig.model_validate({"benchmarks": [" spy ", "qqq"]}).benchmarks == (
        "SPY",
        "QQQ",
    )
    for bad in (
        {"benchmarks": ["SPY", "spy"]},
        {"benchmarks": [""]},
        {"benchmarks": ["SPY"], "x": 1},
    ):
        with pytest.raises(ValidationError):
            PricesConfig.model_validate(bad)
    path = tmp_path / "prices.yaml"
    path.write_text("benchmarks: [SPY, IWM]\n")
    assert load_prices_config(path).benchmarks == ("SPY", "IWM")


def test_adbe_and_spy_equal_the_raw_files_for_every_session(
    settings: Settings, raw: tuple[Paths, list[date]], monkeypatch: pytest.MonkeyPatch
) -> None:
    paths, days = raw
    store = PriceStore(paths, ticker_changes=RENAME)
    ctx = build_ctx(settings, paths)
    assert run_stage(ctx, store, monkeypatch).status is StageStatus.OK

    built = read(ctx.build_db, "SELECT * FROM prices_daily ORDER BY ticker, date")
    sessions = [d for d in days if d <= AS_OF]
    assert len(sessions) == 300
    for ticker in ("ADBE", "SPY"):
        # Straight from the partition files, not through the store's reader.
        files = [store.partition_path(d) for d in sessions]
        expected = pl.read_parquet(files).filter(pl.col("ticker") == ticker).sort("date")
        got = built.filter(pl.col("ticker") == ticker)
        assert got["date"].to_list() == sessions
        assert got.equals(expected.select(got.columns)), ticker  # every column, every session
    # Every listed class (GOOG too) and the benchmark; not ZZZZ, which no company lists.
    assert sorted(set(built["ticker"])) == ["ADBE", "GOOG", "GOOGL", "SPY", "TXCP"]
    assert built["date"].max() == AS_OF, "nothing newer than the build's price as-of"


def test_splits_are_netted_and_trimmed(
    settings: Settings, raw: tuple[Paths, list[date]], monkeypatch: pytest.MonkeyPatch
) -> None:
    paths, _ = raw
    store = PriceStore(paths, ticker_changes=RENAME)
    ctx = build_ctx(settings, paths)
    run_stage(ctx, store, monkeypatch)
    splits = read(ctx.build_db, "SELECT * FROM price_splits ORDER BY ticker, execution_date")
    assert splits.rows() == [
        ("ADBE", date(2026, 3, 2), 3_000.0, 3_000.0),  # two legs, one row, ratio 1
        ("ADBE", date(2026, 9, 1), 1.0, 2.0),
        ("GOOGL", date(2026, 7, 15), 1.0, 20.0),
        ("TXCP", date(2026, 6, 1), 1.0, 3.0),  # filed under TCBI, followed to TXCP
    ]


def test_renamed_ticker_arrives_under_its_current_symbol(
    settings: Settings, raw: tuple[Paths, list[date]], monkeypatch: pytest.MonkeyPatch
) -> None:
    paths, _ = raw
    store = PriceStore(paths, ticker_changes=RENAME)
    ctx = build_ctx(settings, paths)
    run_stage(ctx, store, monkeypatch)
    txcp = read(ctx.build_db, "SELECT date, close FROM prices_daily WHERE ticker = 'TXCP'")
    assert txcp.height == 300
    first: date = txcp["date"].min()  # pyright: ignore[reportAssignmentType]
    assert txcp.filter(pl.col("date") == first)["close"].item() == fixture_bar("TCBI", first).close


def test_missing_benchmark_warns_and_no_as_of_empties_the_tables(
    settings: Settings, raw: tuple[Paths, list[date]], monkeypatch: pytest.MonkeyPatch
) -> None:
    paths, _ = raw
    store = PriceStore(paths, ticker_changes=[])
    monkeypatch.setattr(
        "glint.pipeline.stages.load_prices_config",
        lambda: PricesConfig(benchmarks=("SPY", "NOPE")),
    )
    ctx = build_ctx(settings, paths)
    result = run_stage(ctx, store, monkeypatch)
    assert result.status is StageStatus.WARN
    assert result.warnings == [
        f"benchmark NOPE has no bars on disk up to {AS_OF}: comparisons against it are missing"
    ]
    assert result.counts["benchmarks_missing"] == 1 and result.counts["tickers"] == 6

    empty = build_ctx(settings, paths, as_of=None, build_id="20261121T101500Z")
    result = run_stage(empty, store, monkeypatch)
    assert result.status is StageStatus.WARN
    assert read(empty.build_db, "SELECT count(*) AS n FROM prices_daily")["n"].item() == 0


def test_bars_for_build_reads_only_what_it_is_asked_for(raw: tuple[Paths, list[date]]) -> None:
    paths, _ = raw
    store = PriceStore(paths, ticker_changes=[])
    copy = bars_for_build(store, ["SPY", "ADBE", "SPY", "MISSING"], AS_OF)
    assert copy.wanted == ["ADBE", "MISSING", "SPY"]
    assert copy.without_bars == ["MISSING"]
    assert sorted(set(copy.bars["ticker"])) == ["ADBE", "SPY"]
    assert set(copy.splits["ticker"]) == {"ADBE"}


def test_partial_run_on_an_older_build_keeps_its_symbols(
    settings: Settings, raw: tuple[Paths, list[date]], monkeypatch: pytest.MonkeyPatch
) -> None:
    """`--only price_bars` on a build whose as-of (6 Nov) predates TCBI's rename to TXCP
    (9 Nov), with the rename already on disk: the build still says TCBI, so the bars stay TCBI."""
    paths, days = raw
    store = PriceStore(paths, ticker_changes=RENAME)
    old = date(2026, 11, 6)
    ctx = build_ctx(settings, paths, as_of=old, build_id="20261107T091500Z")
    with connect_build(ctx) as con:
        con.execute(
            "UPDATE companies SET tickers = ['TCBI'], primary_ticker = 'TCBI'"
            " WHERE cik = '0001077428'"
        )
    assert run_stage(ctx, store, monkeypatch).status is StageStatus.OK
    rows = read(ctx.build_db, "SELECT ticker, count(*) AS n, max(date) AS last FROM prices_daily"
                " WHERE ticker IN ('TCBI', 'TXCP') GROUP BY ticker")  # fmt: skip
    assert rows.rows() == [("TCBI", len([d for d in days if d <= old]), old)]
    splits = read(ctx.build_db, "SELECT ticker FROM price_splits WHERE ticker LIKE 'T%'")
    assert splits["ticker"].to_list() == ["TCBI"]


def test_runner_plans_price_bars_with_its_inputs(settings: Settings) -> None:
    from glint.contracts.pipeline import BuildOptions  # noqa: PLC0415
    from glint.core.errors import GlintError  # noqa: PLC0415
    from glint.pipeline.runner import Runner  # noqa: PLC0415
    from glint.pipeline.stages import default_stages  # noqa: PLC0415

    runner = Runner(settings, default_stages())
    runs, partial = runner.plan(BuildOptions(), only=["price_bars"])
    assert partial and [r.name for r in runs if r.selected] == ["price_bars", "publish"]
    # Rerunning price_stats changes the as-of the bars are cut at, so price_bars must come too.
    with pytest.raises(GlintError, match="price_bars"):
        runner.plan(BuildOptions(), only=["price_stats"])
    runs, _ = runner.plan(BuildOptions(), only=["metrics"])  # metrics doesn't read the bars
    assert [r.name for r in runs if r.selected] == ["metrics", "publish"]
