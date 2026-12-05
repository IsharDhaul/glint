"""Stored reports (WT-29 step 5): immutable versions in `research_reports` and `claims`.

Both tables are insert-only (SQLite triggers reject UPDATE and DELETE). A new report on the same
ticker is a new row; "latest" is the newest by `created_at`. A report and its claims are written
in one transaction, so a report never exists without its claims.

The digest is stored whole (`digest_json`), so the page, the pitch and the agents read exactly
what the report was written from.
"""

import json
import sqlite3
from datetime import date, datetime

from glint.contracts.enums import Basis, ClaimSource, ReportMode, Unit
from glint.contracts.llm import GroundingResult
from glint.contracts.research import Claim, ReportSection, ResearchReport
from glint.research.digest import Digest
from glint.research.report import StoredNarrative, section_claim_ids, section_figures
from glint.user.repos import write


def _iso(d: date | datetime | None) -> str | None:
    return None if d is None else d.isoformat()


def save_report(
    con: sqlite3.Connection,
    owner_id: str,
    report: ResearchReport,
    digest: Digest,
    narrative: StoredNarrative,
) -> None:
    created = report.created_at.isoformat()
    with write(con):
        con.execute(
            "INSERT INTO research_reports (id, owner_id, ticker, cik, build_id, accessions_json,"
            " prompt_version, mode, plain_reason, digest_json, narrative_json, grounding_json,"
            " created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [
                report.id,
                owner_id,
                report.ticker,
                report.cik,
                report.build_id,
                json.dumps(report.accessions),
                report.prompt_version,
                report.mode.value,
                report.plain_reason,
                digest.model_dump_json(),
                narrative.model_dump_json(),
                None if report.grounding is None else report.grounding.model_dump_json(),
                created,
            ],
        )
        con.executemany(
            "INSERT INTO claims (id, owner_id, report_id, key, value, unit, source_kind,"
            " source_id, basis, period_end, accession, filed, build_id, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [
                [
                    c.id,
                    owner_id,
                    report.id,
                    c.key,
                    c.value,
                    c.unit.value,
                    c.source_kind.value,
                    c.source_id,
                    None if c.basis is None else c.basis.value,
                    _iso(c.period_end),
                    c.accession,
                    _iso(c.filed),
                    c.build_id,
                    created,
                ]
                for c in report.claims
            ],
        )


def _date(v: str | None) -> date | None:
    return None if v is None else date.fromisoformat(v)


def _claims(con: sqlite3.Connection, owner_id: str, report_id: str) -> list[Claim]:
    rows = con.execute(
        "SELECT id, key, value, unit, source_kind, source_id, basis, period_end, accession, filed,"
        " build_id FROM claims WHERE owner_id = ? AND report_id = ? ORDER BY rowid",
        [owner_id, report_id],
    ).fetchall()
    return [
        Claim(
            id=r["id"],
            key=r["key"],
            value=r["value"],
            unit=Unit(r["unit"]),
            source_kind=ClaimSource(r["source_kind"]),
            source_id=r["source_id"],
            basis=None if r["basis"] is None else Basis(r["basis"]),
            period_end=_date(r["period_end"]),
            accession=r["accession"],
            filed=_date(r["filed"]),
            build_id=r["build_id"],
        )
        for r in rows
    ]


def _report(con: sqlite3.Connection, owner_id: str, row: sqlite3.Row) -> ResearchReport:
    claims = _claims(con, owner_id, row["id"])
    by_key = {c.key: c for c in claims}
    digest = Digest.model_validate_json(row["digest_json"])
    stored = StoredNarrative.model_validate_json(row["narrative_json"])
    mapped = section_figures(digest)
    sections = [
        ReportSection(
            key=s.key,
            title=s.title,
            text=s.text,
            claim_ids=section_claim_ids(mapped, by_key, s.key, s.claim_keys),
        )
        for s in stored.sections
    ]
    grounding = (
        None
        if row["grounding_json"] is None
        else GroundingResult.model_validate_json(row["grounding_json"])
    )
    return ResearchReport(
        id=row["id"],
        ticker=row["ticker"],
        cik=row["cik"],
        build_id=row["build_id"],
        accessions=json.loads(row["accessions_json"]),
        prompt_version=row["prompt_version"],
        mode=ReportMode(row["mode"]),
        plain_reason=row["plain_reason"],
        sections=sections,
        claims=claims,
        grounding=grounding,
        created_at=datetime.fromisoformat(row["created_at"]),
    )


def get_report(con: sqlite3.Connection, owner_id: str, report_id: str) -> ResearchReport | None:
    row = con.execute(
        "SELECT * FROM research_reports WHERE owner_id = ? AND id = ?", [owner_id, report_id]
    ).fetchone()
    return None if row is None else _report(con, owner_id, row)


def latest_report(con: sqlite3.Connection, owner_id: str, cik: str) -> ResearchReport | None:
    """The newest report on a company, by CIK: any of its share-class tickers finds it."""
    row = con.execute(
        "SELECT * FROM research_reports WHERE owner_id = ? AND cik = ?"
        " ORDER BY created_at DESC, rowid DESC LIMIT 1",
        [owner_id, cik],
    ).fetchone()
    return None if row is None else _report(con, owner_id, row)


def get_digest(con: sqlite3.Connection, owner_id: str, report_id: str) -> Digest | None:
    """The digest a stored report was written from (for the pitch and the agents)."""
    row = con.execute(
        "SELECT digest_json FROM research_reports WHERE owner_id = ? AND id = ?",
        [owner_id, report_id],
    ).fetchone()
    return None if row is None else Digest.model_validate_json(row["digest_json"])


def get_narrative(con: sqlite3.Connection, owner_id: str, report_id: str) -> StoredNarrative | None:
    row = con.execute(
        "SELECT narrative_json FROM research_reports WHERE owner_id = ? AND id = ?",
        [owner_id, report_id],
    ).fetchone()
    return None if row is None else StoredNarrative.model_validate_json(row["narrative_json"])
