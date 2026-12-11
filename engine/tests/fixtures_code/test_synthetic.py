# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false
from pathlib import Path

import duckdb
import orjson
import pytest
from fastapi.testclient import TestClient

from glint.api.app import create_app
from glint.contracts.db import DB_SCHEMA_VERSION
from glint.contracts.enums import NON_NULL_NOTE_CODES, NoteCode
from glint.contracts.metrics import load_registry
from glint.core.paths import Paths
from glint.fixtures import coherent, synthetic

N = 300
PAIR = len(coherent.PROFILES)  # `run` adds the coherent pair (fixtures/coherent.py) after the N


@pytest.fixture
def built(db_dir: Path, tmp_path: Path) -> tuple[Path, Path, synthetic.SyntheticBuild]:
    mocks = tmp_path / "mocks"
    db_path, build = synthetic.run(N, 7, Paths.from_settings(), mocks)
    return db_path, mocks, build


def test_rows_are_unmistakably_synthetic(
    built: tuple[Path, Path, synthetic.SyntheticBuild],
) -> None:
    db_path, _, _ = built
    with duckdb.connect(str(db_path), read_only=True) as con:
        assert con.execute("SELECT count(*) FROM metrics_snapshot").fetchone() == (N + PAIR,)
        assert con.execute("SELECT DISTINCT kind FROM companies").fetchall() == [("synthetic",)]
        assert con.execute("SELECT DISTINCT kind FROM metrics_snapshot").fetchall() == [
            ("synthetic",)
        ]
        names = con.execute(
            "SELECT min(primary_ticker), max(name), min(cik) FROM companies"
            " WHERE cik < '9100000000'"
        ).fetchone()
        assert names == ("SYN0001", f"Synthetic Co {N:04d}", "9000000001")
        pair = con.execute("SELECT primary_ticker FROM companies WHERE cik >= '9100000000'")
        assert pair.fetchall() == [("SYNQ",), ("SYNW",)]
        meta = dict(con.execute("SELECT key, value FROM build_meta").fetchall())
        assert meta["synthetic"] == "true"
        assert meta["db_schema_version"] == str(DB_SCHEMA_VERSION)


def test_every_null_has_a_valid_reason(built: tuple[Path, Path, synthetic.SyntheticBuild]) -> None:
    _, _, build = built
    nulls = 0
    cells = 0
    for values, notes in zip(build.values, build.notes, strict=True):
        for mid, v in values.items():
            cells += 1
            if v is None:
                nulls += 1
                assert mid in notes
                assert notes[mid][0] not in NON_NULL_NOTE_CODES
            elif mid in notes:
                assert notes[mid][0] in NON_NULL_NOTE_CODES
    assert 0.05 < nulls / cells < 0.2


def test_nm_follows_applicability(built: tuple[Path, Path, synthetic.SyntheticBuild]) -> None:
    db_path, _, _ = built
    with duckdb.connect(str(db_path), read_only=True) as con:
        bank_gm = con.execute(
            "SELECT DISTINCT n.code FROM metric_notes n JOIN companies c USING (cik) "
            "WHERE c.sector = 'Banks' AND n.metric_id = 'gross_margin'"
        ).fetchall()
    assert bank_gm in ([], [(NoteCode.NOT_APPLICABLE_SECTOR.value,)])


def test_same_seed_same_build(db_dir: Path) -> None:
    reg = load_registry(treat_all_as_live=True)
    a = synthetic.generate(50, 7, reg)
    b = synthetic.generate(50, 7, reg)
    assert a.values == b.values and a.notes == b.notes


def test_api_meta_reports_synthetic(built: tuple[Path, Path, synthetic.SyntheticBuild]) -> None:
    r = TestClient(create_app()).get("/api/meta")
    assert r.status_code == 200
    body = r.json()
    assert body["synthetic"] is True
    assert body["build_id"] == "synthetic"
    assert body["universe_counts"]["companies"] == N + PAIR


def test_mocks_exported(built: tuple[Path, Path, synthetic.SyntheticBuild]) -> None:
    _, mocks, _ = built
    meta = orjson.loads((mocks / "meta.json").read_bytes())
    assert meta["synthetic"] is True
    metrics = orjson.loads((mocks / "metrics.json").read_bytes())
    assert len(metrics["metrics"]) == 71
    companies = orjson.loads((mocks / "companies.json").read_bytes())
    assert companies["synthetic"] is True
    assert companies["rows"][0]["ticker"] == "SYN0001"


def test_reason_codes_match_the_formula_rules(
    built: tuple[Path, Path, synthetic.SyntheticBuild],
) -> None:
    _, _, build = built
    codes = {(mid, code) for notes in build.notes for mid, (code, _) in notes.items()}
    assert ("interest_coverage", NoteCode.NO_INTEREST_EXPENSE) in codes
    assert ("interest_coverage", NoteCode.NEGATIVE_DENOMINATOR) not in codes
    assert ("roic", NoteCode.ASSUMED_TAX_RATE) in codes


def test_every_null_cell_in_the_db_has_a_note(
    built: tuple[Path, Path, synthetic.SyntheticBuild],
) -> None:
    db_path, _, _ = built
    reg = load_registry(treat_all_as_live=True)
    with duckdb.connect(str(db_path), read_only=True) as con:
        for m in reg:
            orphans = con.execute(
                f"SELECT count(*) FROM metrics_snapshot s LEFT JOIN metric_notes n "
                f"ON n.cik = s.cik AND n.metric_id = '{m.id}' "
                f"WHERE s.{m.id} IS NULL AND n.code IS NULL"
            ).fetchone()
            assert orphans == (0,), m.id


def test_meta_trusts_the_build_over_the_pointer(
    built: tuple[Path, Path, synthetic.SyntheticBuild], db_dir: Path
) -> None:
    pointer = db_dir / "current.json"
    pointer.write_text(pointer.read_text().replace('"synthetic": true', '"synthetic": false'))
    body = TestClient(create_app()).get("/api/meta").json()
    assert body["synthetic"] is True
    assert body["warnings"] == ["Synthetic data: not real companies or numbers."]


# --- The DCF inputs (WT-53 step 0) -------------------------------------------------------------


def test_dcf_inputs_follow_the_build_metrics(
    built: tuple[Path, Path, synthetic.SyntheticBuild],
) -> None:
    """`fcf` and `diluted_shares` are the build's own metrics restated: FCF = fcf_yield x market
    cap and shares x price = market cap, so a DCF on them agrees with the metrics beside it."""
    db_path, _, build = built
    with duckdb.connect(str(db_path), read_only=True) as con:
        # The coherent pair has full filings of its own (tests/fixtures_code/test_coherent.py).
        drawn = "cik < '9100000000'"
        fcf = dict(
            con.execute(
                f"SELECT cik, value FROM financials WHERE line_item = 'fcf' AND {drawn}"
            ).fetchall()
        )
        sh = dict(
            con.execute(
                f"SELECT cik, value FROM financials WHERE line_item = 'diluted_shares' AND {drawn}"
            ).fetchall()
        )
        kinds = con.execute(
            f"SELECT DISTINCT line_item, basis, unit FROM financials WHERE {drawn} ORDER BY 1"
        ).fetchall()
    assert kinds == [("diluted_shares", "q", "shares"), ("fcf", "ttm", "USD")]
    checked = 0
    for c, v in zip(build.companies, build.values, strict=True):
        cap, price, y = v["market_cap"], v["price"], v["fcf_yield"]
        has_cap = isinstance(cap, float)
        # A missing metric leaves no row: FCF needs the cap and the yield, shares the cap and price.
        assert (c.cik in fcf) == (has_cap and isinstance(y, float))
        assert (c.cik in sh) == (has_cap and isinstance(price, float))
        if isinstance(cap, float) and isinstance(y, float):
            assert fcf[c.cik] == pytest.approx(cap * y, abs=1e-5)
            checked += 1
        if isinstance(cap, float) and isinstance(price, float):
            assert sh[c.cik] * price == pytest.approx(cap, rel=1e-6)
    assert checked > N * 0.8
    assert any(x < 0 for x in fcf.values()), "some companies must have FCF <= 0 (a DCF n/m)"


def test_dcf_inputs_are_off_by_default(tmp_path: Path) -> None:
    """The research recording suite and many tests add their own filing rows to this build."""
    registry = load_registry(treat_all_as_live=True)
    path = tmp_path / "plain.duckdb"
    synthetic.write_build(synthetic.generate(60, 7, registry), registry, path)
    with duckdb.connect(str(path), read_only=True) as con:
        assert con.execute("SELECT count(*) FROM financials").fetchone() == (0,)


def test_the_mock_dcf_has_values_and_every_nm_has_its_reason(
    built: tuple[Path, Path, synthetic.SyntheticBuild],
) -> None:
    _, mocks, _ = built
    dcf = orjson.loads((mocks / "valuation_dcf.json").read_bytes())
    values = [r for r in dcf.values() if r["result"]["value_per_share"] is not None]
    nm = [r for r in dcf.values() if r["result"]["value_per_share"] is None]
    assert values and nm
    assert all(r["result"]["note"] is not None for r in nm)
    assert any(r["result"]["note"]["code"] == "NEGATIVE_DENOMINATOR" for r in nm)


def test_the_dcf_cases_reach_every_branch_and_every_refusal(
    built: tuple[Path, Path, synthetic.SyntheticBuild],
) -> None:
    """The web's port of the DCF must reproduce every one of these (web/src/mocks/dcf.test.ts)."""
    _, mocks, _ = built
    cases = orjson.loads((mocks / "valuation_dcf_cases.json").read_bytes())
    kinds = {c["kind"] for c in cases}
    assert {"value", "fcf_not_positive", "equity_not_positive", "not_applicable_sector"} <= kinds
    assert "refused" in kinds
    assert all("refused" in c for c in cases if c["kind"] == "refused")
    assert all(c["response"]["set_by"] == "person" for c in cases if c["kind"] != "refused")
    # A higher growth rate cures a company whose equity is not positive at the defaults.
    cured = [
        c for c in cases
        if c["kind"] == "equity_not_positive" and c["response"]["result"]["value_per_share"]
    ]  # fmt: skip
    assert cured
    cfg = orjson.loads((mocks / "valuation_config.json").read_bytes())
    assert (cfg["growth"]["min"], cfg["growth"]["max"]) == (-0.1, 0.25)
