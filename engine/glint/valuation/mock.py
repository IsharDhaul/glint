"""Valuation answers for mock mode (WT-25): `web/mocks/valuation_{comps,dcf}.json`.

`glint fixtures synthetic` calls `export_mocks` after writing the synthetic build. Each file maps a
ticker to the API's answer for it, computed by the same code the API runs (comps, and a DCF on the
config defaults, `set_by: default`). The synthetic build has no filing rows, so its DCFs show the
missing-input reason: what the page must render when a DCF can't run.
"""

from pathlib import Path

import duckdb
import orjson

from glint.contracts.config import load_valuation
from glint.contracts.enums import AssumptionSetter
from glint.contracts.metrics import load_registry
from glint.valuation.comps import build_comps
from glint.valuation.service import build_dcf, defaults

MOCK_FILES = ("valuation_comps.json", "valuation_dcf.json")


def export_mocks(build_db: Path, tickers: list[str], out: Path) -> None:
    cfg = load_valuation()
    registry = load_registry(treat_all_as_live=True)
    with duckdb.connect(str(build_db), read_only=True) as con:
        row = con.execute("SELECT value FROM build_meta WHERE key = 'build_id'").fetchone()
        build_id = str(row[0]) if row else None
        comps: dict[str, object] = {}
        dcfs: dict[str, object] = {}
        for ticker in tickers:
            hit = con.execute(
                "SELECT cik FROM metrics_snapshot WHERE ticker = ?", [ticker]
            ).fetchone()
            if hit is None:
                continue
            c = build_comps(con.cursor(), hit[0], cfg.peers, registry, build_id)
            d = build_dcf(
                con.cursor(), hit[0], assumptions=defaults(cfg.dcf),
                set_by=AssumptionSetter.DEFAULT, cfg=cfg.dcf, build_id=build_id,
            )  # fmt: skip
            comps[ticker] = c.model_dump(mode="json")
            dcfs[ticker] = d.model_dump(mode="json")
    out.mkdir(parents=True, exist_ok=True)
    for name, body in zip(MOCK_FILES, (comps, dcfs), strict=True):
        (out / name).write_bytes(
            orjson.dumps(body, option=orjson.OPT_INDENT_2 | orjson.OPT_SORT_KEYS) + b"\n"
        )
