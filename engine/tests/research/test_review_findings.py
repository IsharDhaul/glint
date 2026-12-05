"""Cases from the WT-29 review: partial narratives, outages, refusals, names and years in prose,
history gaps, sourced flag evidence, filing failures and share classes."""

import itertools
from collections.abc import Iterator
from dataclasses import replace
from datetime import UTC, date, datetime
from pathlib import Path

import duckdb
import pytest

from glint.api.search import SearchIndex
from glint.contracts.config import load_valuation
from glint.contracts.enums import ClaimSource, LlmMode, ReportMode
from glint.contracts.metrics import load_registry
from glint.core.paths import Paths
from glint.llm.client import Gateway
from glint.llm.config import GatewayConfig
from glint.llm.gateway import recordings_dir
from glint.llm.transport import ModelCallError, RawResponse, ReplayTransport, Request, Usage
from glint.research.claims import unresolved
from glint.research.digest import Digest
from glint.research.service import Made, make_report, report_on_build
from glint.research.suite import BUILD_ID, NO_FILING, SUITE, suite_digest, write_suite_build
from glint.user.db import UserDatabase
from tests.conftest import make_settings
from tests.research.conftest import company_cik, digest_for, plant_financials

NOW = datetime(2026, 12, 5, 12, 0, tzinfo=UTC)


@pytest.fixture(scope="module")
def suite_db(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, str]:
    path = tmp_path_factory.mktemp("suite") / "suite.duckdb"
    return path, write_suite_build(path)


@pytest.fixture
def cur(suite_db: tuple[Path, str]) -> Iterator[duckdb.DuckDBPyConnection]:
    con = duckdb.connect(str(suite_db[0]), read_only=True)
    yield con
    con.close()


@pytest.fixture
def user_db(tmp_path: Path) -> UserDatabase:
    return UserDatabase(tmp_path / "data" / "user.sqlite")


def cfg(tmp_path: Path, **changes: object) -> GatewayConfig:
    s = make_settings(db_dir=tmp_path / "data", raw_dir=tmp_path / "raw",
                      llm_cache_dir=tmp_path / "c", llm_mode=LlmMode.REPLAY.value)  # fmt: skip
    return replace(GatewayConfig.resolve(s), **changes)  # type: ignore[arg-type]


class Scripted:
    """Replays the suite's recordings, except the calls listed: refuse or fail those."""

    def __init__(self, *, refuse: set[int] = frozenset(), fail: set[int] = frozenset()):  # type: ignore[assignment]
        self.inner = ReplayTransport(recordings_dir(SUITE))
        self.refuse, self.fail, self.n = refuse, fail, 0

    def send(self, request: Request) -> RawResponse:
        self.n += 1
        if self.n in self.fail:
            raise ModelCallError("503 overloaded")
        if self.n in self.refuse:
            return RawResponse(model="m", text="", stop_reason="refusal", usage=Usage(100, 0))
        return self.inner.send(request)


def run(cur: duckdb.DuckDBPyConnection, suite_db: tuple[Path, str], user_db: UserDatabase,
        gateway: Gateway) -> Made:  # fmt: skip
    ids = itertools.count()
    return make_report(
        cur, suite_db[1], registry=load_registry(treat_all_as_live=True), build_id=BUILD_ID,
        valuation=load_valuation(), filing=None, filing_null_reason=NO_FILING, user_db=user_db,
        gateway=gateway, tickers=lambda _t: True, clock=lambda: NOW,
        make_id=lambda: f"r{next(ids):04d}",
    )  # fmt: skip


def test_budget_running_out_mid_report_is_reported(
    cur: duckdb.DuckDBPyConnection, suite_db: tuple[Path, str], user_db: UserDatabase,
    tmp_path: Path,
) -> None:  # fmt: skip
    gw = Gateway(cfg(tmp_path, run_budget_usd=0.05), ReplayTransport(recordings_dir(SUITE)),
                 user_db, clock=lambda: NOW)  # fmt: skip
    made = run(cur, suite_db, user_db, gw)
    texts = [s.text is not None for s in made.report.sections]
    assert texts[0] and not all(texts), texts
    g = made.report.grounding
    assert g is not None and not g.passed and g.fallback
    assert any("run's model budget is spent" in r for r in g.reasons)


def test_an_outage_stops_the_run_and_says_so(
    cur: duckdb.DuckDBPyConnection, suite_db: tuple[Path, str], user_db: UserDatabase,
    tmp_path: Path,
) -> None:  # fmt: skip
    transport = Scripted(fail={1})
    made = run(cur, suite_db, user_db, Gateway(cfg(tmp_path), transport, user_db))
    assert transport.n == 1, "after a model error the other sections aren't asked"
    assert made.report.mode is ReportMode.PLAIN
    assert made.report.plain_reason is not None
    assert made.report.plain_reason.startswith("The model call failed.")


def test_a_refused_section_is_named_and_the_rest_are_written(
    cur: duckdb.DuckDBPyConnection, suite_db: tuple[Path, str], user_db: UserDatabase,
    tmp_path: Path,
) -> None:  # fmt: skip
    made = run(cur, suite_db, user_db, Gateway(cfg(tmp_path), Scripted(refuse={1}), user_db))
    r = made.report
    assert r.mode is ReportMode.FULL
    assert r.sections[0].text is None and all(s.text for s in r.sections[1:])
    assert r.grounding is not None and not r.grounding.passed and r.grounding.fallback
    assert any(x.startswith("business: The model declined") for x in r.grounding.reasons)


@pytest.fixture(scope="module")
def digest(suite_db: tuple[Path, str]) -> Digest:
    return suite_digest(*suite_db)


@pytest.mark.parametrize(
    ("text", "ok"),
    [
        ("The shares sit near their 52-week high.", True),  # a numeral-word in a label
        ("There are 52 peers.", False),  # the same digits, not as the name
        ("Synthetic Co 0001 files with the SEC.", True),  # the company's name
        ("Sales were 2025 units.", False),  # a provenance year, not used as a year
        ("Figures run to 2025.", True),
        ("In fiscal 2025 revenue rose.", True),
    ],
)
def test_names_and_years_resolve_only_as_names_and_years(
    digest: Digest, text: str, ok: bool
) -> None:
    assert (unresolved(text, digest) == []) is ok


def test_a_missing_history_year_stays_visible(build: duckdb.DuckDBPyConnection) -> None:
    cik = company_cik(build)
    build.execute("DELETE FROM metric_history WHERE cik = ? AND metric_id = 'gross_margin'", [cik])
    build.execute(
        "INSERT INTO metric_history VALUES (?, 'gross_margin', 'fy', '2022-12-31', 0.4),"
        " (?, 'gross_margin', 'fy', '2023-12-31', NULL), (?, 'gross_margin', 'fy', '2024-12-31', 0.5)",
        [cik, cik, cik],
    )
    s = next(h for h in digest_for(build, cik).history if h.metric_id == "gross_margin")
    assert [p.display for p in s.points] == ["40.0%", "—", "50.0%"]
    assert s.points[1].note is not None


def test_restated_flag_evidence_cites_its_filing(build: duckdb.DuckDBPyConnection) -> None:
    cik = company_cik(build)
    plant_financials(build, cik)
    build.execute(
        "INSERT INTO flags VALUES (?, 'restated', 'Prior figures were revised. What changed?', ?)",
        [cik, '{"line_item": "revenue", "period_end": "2025-09-30", "first_filed_value": 1.2e9,'
              ' "value": 1.24e9, "change": 0.0333}'],
    )  # fmt: skip
    figs = {f.key: f for f in digest_for(build, cik).figures()}
    value = figs["flag.restated.value"]
    assert value.source_kind is ClaimSource.LINE_ITEM
    assert (value.period_end, value.accession) == (date(2025, 9, 30), "0009000001-25-000031")
    assert figs["flag.restated.first_filed_value"].period_end == date(2025, 9, 30)


def test_a_filing_that_cant_be_read_is_named(
    cur: duckdb.DuckDBPyConnection, suite_db: tuple[Path, str], user_db: UserDatabase,
    tmp_path: Path,
) -> None:  # fmt: skip
    made = report_on_build(
        cur, "SYN0001", build_id=BUILD_ID, synthetic=False,
        index=SearchIndex.from_connection(cur), paths=Paths(raw_dir=tmp_path, db_dir=tmp_path),
        user_db=user_db, gateway=None, no_llm=True,
        filing=lambda _t, _p: (None, "filing text unavailable: no SEC download (test)"),
    )  # fmt: skip
    assert made.digest.filing is None
    assert made.digest.filing_null_reason == "filing text unavailable: no SEC download (test)"
