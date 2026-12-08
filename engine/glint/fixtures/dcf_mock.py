"""Mock data for the research page's valuation sliders (WT-53 step 1), written by
`glint fixtures synthetic`.

Mock mode has no server, so the browser's mock answers `POST /api/valuation/{ticker}/dcf` with a
port of the engine's DCF (`web/src/mocks/dcf.ts`). Nothing in it is trusted on its own: this file
holds what the engine computed for a spread of companies and assumptions (values, n/m reasons, and
the refusal sentences for out-of-range requests), and a web test requires the port to reproduce
every one of them.

- `valuation_config.json`: `GET /api/valuation/config`, read from `config/valuation.yaml`.
- `valuation_dcf_cases.json`: `[{ticker, assumptions, response | refused}]`.
"""

from pathlib import Path
from typing import Any

import duckdb
import orjson

from glint.contracts.config import DcfConfig, load_valuation
from glint.contracts.enums import AssumptionSetter, NoteCode
from glint.contracts.valuation import (
    AssumptionRange,
    DcfAssumptions,
    DcfConfigResponse,
    DcfResponse,
    YearsRange,
)
from glint.valuation.service import AssumptionError, build_dcf, defaults

# A spread that reaches every branch of the method: a value, equity <= 0 at the defaults that a
# higher growth rate cures, the far corners of the allowed ranges, a short and a long horizon.
CHOICES: tuple[tuple[float, float, float, int | None], ...] = (
    (0.15, 0.09, 0.025, 10),
    (-0.05, 0.12, 0.01, 5),
    (0.25, 0.05, 0.03, 1),
    (-0.10, 0.15, 0.0, 10),
    (0.08, 0.09, 0.03, None),
    (0.25, 0.07, 0.04, 10),
)
# Out of range on purpose: the engine's refusal sentences, one per kind.
REFUSED: tuple[tuple[float, float, float, int | None], ...] = (
    (0.5, 0.09, 0.025, 10),
    (0.05, 0.09, 0.08, 10),
    (0.05, 0.09, 0.025, 11),
    (0.05, 0.03, 0.025, 0),
)
PER_KIND = 2  # companies per kind of default result


def config_response(cfg: DcfConfig, build_id: str | None) -> DcfConfigResponse:
    """What `GET /api/valuation/config` answers (the route builds the same body)."""

    def rng(r: Any) -> AssumptionRange:
        return AssumptionRange(default=r.default, min=r.min, max=r.max)

    assert cfg.explicit_years is not None and cfg.min_discount_minus_terminal is not None
    return DcfConfigResponse(
        build_id=build_id,
        growth=rng(cfg.growth),
        discount_rate=rng(cfg.discount_rate),
        terminal_growth=rng(cfg.terminal_growth),
        years=YearsRange(default=cfg.explicit_years, min=1, max=cfg.explicit_years),
        min_discount_minus_terminal=cfg.min_discount_minus_terminal,
    )


def _kind(res: DcfResponse) -> str:
    """Which branch of the method a default result took: it decides which companies are sampled."""
    r = res.result
    if r.value_per_share is not None:
        return "value"
    code = r.note.code if r.note is not None else None
    if code is NoteCode.NEGATIVE_DENOMINATOR:
        fcf = next((i.value for i in res.inputs if i.name == "fcf_ttm"), None)
        return "fcf_not_positive" if fcf is not None and fcf <= 0 else "equity_not_positive"
    return code.value.lower() if code is not None else "other"


def export_mocks(build_db: Path, tickers: list[str], out: Path) -> None:
    cfg = load_valuation().dcf
    cases: list[dict[str, Any]] = []
    with duckdb.connect(str(build_db), read_only=True) as con:
        row = con.execute("SELECT value FROM build_meta WHERE key = 'build_id'").fetchone()
        build_id = str(row[0]) if row else None
        picked: dict[str, list[tuple[str, str]]] = {}
        for ticker in tickers:
            hit = con.execute(
                "SELECT cik FROM metrics_snapshot WHERE ticker = ?", [ticker]
            ).fetchone()
            if hit is None:
                continue
            base = build_dcf(
                con.cursor(), hit[0], assumptions=defaults(cfg),
                set_by=AssumptionSetter.DEFAULT, cfg=cfg, build_id=build_id,
            )  # fmt: skip
            kind = _kind(base)
            if len(picked.setdefault(kind, [])) < PER_KIND:
                picked[kind].append((ticker, hit[0]))
        for kind in sorted(picked):
            for ticker, cik in picked[kind]:
                for g, r, t, y in CHOICES:
                    a = DcfAssumptions(growth=g, discount_rate=r, terminal_growth=t, years=y)
                    resp = build_dcf(
                        con.cursor(), cik, assumptions=a, set_by=AssumptionSetter.PERSON,
                        cfg=cfg, build_id=build_id,
                    )  # fmt: skip
                    cases.append(
                        {"ticker": ticker, "kind": kind, "assumptions": a.model_dump(mode="json"),
                         "response": resp.model_dump(mode="json")}
                    )  # fmt: skip
        first = next(iter(picked.get("value", [("", "")])))[1]
        for g, r, t, y in REFUSED:
            a = DcfAssumptions(growth=g, discount_rate=r, terminal_growth=t, years=y)
            try:
                build_dcf(
                    con.cursor(), first, assumptions=a, set_by=AssumptionSetter.PERSON,
                    cfg=cfg, build_id=build_id,
                )  # fmt: skip
            except AssumptionError as exc:
                cases.append(
                    {"ticker": "", "kind": "refused", "assumptions": a.model_dump(mode="json"),
                     "refused": "; ".join(exc.problems)}
                )  # fmt: skip
    opts = orjson.OPT_INDENT_2 | orjson.OPT_SORT_KEYS
    out.mkdir(parents=True, exist_ok=True)
    (out / "valuation_config.json").write_bytes(
        orjson.dumps(config_response(cfg, build_id).model_dump(mode="json"), option=opts) + b"\n"
    )
    (out / "valuation_dcf_cases.json").write_bytes(orjson.dumps(cases, option=opts) + b"\n")
