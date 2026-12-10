"""Which filing, which documents (WT-24 step 1). Pure apart from `read_submission_doc`.

- The filing comes from the company's submissions index (`filings.recent`, which carries each
  filing's primary document), never from a guess at file names.
- Amendments (`/A`) are left out: they often carry only Part III or one exhibit.
- A filing's other documents and their exhibit types come from its EDGAR filing index page
  (`<accession>-index.htm`), the only place SEC lists exhibit types.
"""

import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

import orjson
from selectolax.lexbor import LexborHTMLParser

from glint.filingtext.zipmember import read_member

ARCHIVES = "https://www.sec.gov/Archives/edgar/data"


@dataclass(frozen=True)
class FilingRef:
    cik: str  # 10 digits
    accession: str  # 0000320193-26-000026
    form: str
    filed: date
    report_date: date | None
    primary_document: str

    @property
    def folder_url(self) -> str:
        return f"{ARCHIVES}/{int(self.cik)}/{self.accession.replace('-', '')}"

    def document_url(self, name: str) -> str:
        return f"{self.folder_url}/{name}"

    @property
    def index_url(self) -> str:
        return f"{self.folder_url}/{self.accession}-index.htm"


@dataclass(frozen=True)
class IndexEntry:
    seq: str
    description: str
    document: str
    type: str  # "10-K", "EX-99.1", ...


def _date(v: Any) -> date | None:
    return date.fromisoformat(v) if v else None


def filings(submission: dict[str, Any]) -> list[FilingRef]:
    """Every filing in a submissions document's `recent` block, newest first."""
    cik = f"{int(submission['cik']):010d}"
    rec: dict[str, list[Any]] = submission.get("filings", {}).get("recent", {})
    forms = rec.get("form", [])
    out = [
        FilingRef(
            cik=cik,
            accession=rec["accessionNumber"][i],
            form=forms[i],
            filed=date.fromisoformat(rec["filingDate"][i]),
            report_date=_date(rec.get("reportDate", [None] * len(forms))[i]),
            primary_document=rec["primaryDocument"][i],
        )
        for i in range(len(forms))
        if rec["primaryDocument"][i]
    ]
    return sorted(out, key=lambda f: (f.filed, f.accession), reverse=True)


def latest_filing(
    submission: dict[str, Any], forms: tuple[str, ...], accession: str | None = None
) -> FilingRef | None:
    """The newest filing of one of `forms` (or the one named by `accession`)."""
    for f in filings(submission):
        if accession is not None:
            if f.accession == accession:
                return f
        elif f.form in forms:
            return f
    return None


def read_submission_doc(zip_path: Path, cik: str) -> dict[str, Any] | None:
    """One company's submissions JSON from the bulk `submissions.zip`."""
    raw = read_member(zip_path, f"CIK{int(cik):010d}.json")  # one entry, not a million (zipmember)
    if raw is None:
        return None
    doc: dict[str, Any] = orjson.loads(raw)
    return doc


_IXBRL_SUFFIX = re.compile(r"\s*iXBRL$")


def parse_filing_index(html: bytes | str) -> list[IndexEntry]:
    """The "Document Format Files" table of an EDGAR filing index page."""
    tree = LexborHTMLParser(html)
    out: list[IndexEntry] = []
    for table in tree.css("table.tableFile"):
        if (table.attributes.get("summary") or "") != "Document Format Files":
            continue
        for row in table.css("tr"):
            cells = row.css("td")
            if len(cells) < 4:
                continue
            link = cells[2].css_first("a")
            name = (link.text(strip=True) if link else cells[2].text(strip=True)) or ""
            name = _IXBRL_SUFFIX.sub("", name)
            if not name:
                continue
            out.append(
                IndexEntry(
                    seq=cells[0].text(strip=True),
                    description=cells[1].text(strip=True),
                    document=name,
                    type=cells[3].text(strip=True),
                )
            )
    return out


def ex99_documents(entries: list[IndexEntry]) -> list[IndexEntry]:
    """HTML EX-99 exhibits in filing order (PDF courtesy copies left out)."""
    return [
        e
        for e in entries
        if e.type.upper().startswith("EX-99") and e.document.lower().endswith((".htm", ".html"))
    ]
