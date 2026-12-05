"""`glint fixtures sec-text`: real filings, trimmed, for the filing-text tests (WT-24).

Everything goes through the SEC gateway (`filingtext/fetch.py`). Output (committed), one folder
per filing under engine/tests/fixtures/sec-text/<TICKER>-<form>/:
  fixture.json           ticker, SEC name, why this filing is a fixture
  filing.json            as `filingtext/fetch.py` writes it
  <document>.gz          each document, trimmed, gzipped
  index.htm.gz           40-F only: the filing index, trimmed to its document table

Trimming keeps what the extractor reads and drops what it can't see: hidden inline-XBRL
(`ix:header`), scripts, styles, images, comments, and every attribute except the style
properties blocks.py reads. Inline-XBRL tags are unwrapped (their text stays). The trimmed HTML
must give exactly the same text and blocks as the original, or the command fails: offsets in the
fixtures are offsets in the real filing.
"""

import asyncio
import gzip
import re
import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path

import orjson
from selectolax.lexbor import LexborHTMLParser, LexborNode

from glint.core.errors import SourceError
from glint.core.http import SecGateway
from glint.core.settings import REPO_ROOT
from glint.filingtext.blocks import html_to_doctext
from glint.filingtext.fetch import INDEX_FILE, MANIFEST, FetchedFiling, fetch_filing
from glint.filingtext.locate import latest_filing

FIXTURE_DIR = REPO_ROOT / "engine" / "tests" / "fixtures" / "sec-text"
SUBMISSIONS_URL = "https://data.sec.gov/submissions/CIK{cik:010d}.json"
MAX_TOTAL_BYTES = 12_000_000


@dataclass(frozen=True)
class TextFixture:
    ticker: str
    cik: int
    accession: str
    role: str


# Pinned filings, so the fixtures (and the tests' expected values) don't move with each new filing.
FILINGS: list[TextFixture] = [
    TextFixture("AAPL", 320193, "0000320193-26-000026", "10-K: Items with a table of contents"),
    TextFixture("AAPL", 320193, "0000320193-26-000020", "10-Q: Part I and Part II Items"),
    TextFixture(
        "TSM", 1046179, "0001628280-26-025362", "20-F with Items, one printed line per block"
    ),
    TextFixture("ASML", 937966, "0001628280-26-011378", "Integrated 20-F: no Item headings"),
    TextFixture("NTR", 1725964, "0001193125-26-081326", "40-F: AIF, MD&A and statements as EX-99"),
]

_KEEP_STYLE = frozenset({"font-weight", "font-style", "font-size", "display", "font"})
_STYLE_DECL = re.compile(r"([a-zA-Z-]+)\s*:\s*([^;]+)")
_DROP_TAGS = ("ix:header", "script", "style", "img", "noscript", "template", "link", "meta")


def _slim_style(style: str) -> str | None:
    kept = [f"{p.strip().lower()}:{v.strip()}" for p, v in _STYLE_DECL.findall(style)
            if p.strip().lower() in _KEEP_STYLE]  # fmt: skip
    return ";".join(kept) or None


def trim_html(raw: bytes) -> bytes:
    """The same text and blocks in far fewer bytes. Raises if the text would change."""
    tree = LexborHTMLParser(raw)
    root = tree.root
    if root is None:
        raise ValueError("empty document")
    # By tag name, not CSS: selectors can't name `ix:` tags.
    nodes = list(root.traverse(include_text=False))
    for node in nodes:
        if node.tag in _DROP_TAGS or node.is_comment_node:
            node.decompose()
    for node in list(root.traverse(include_text=False)):
        if node.tag and node.tag.startswith("ix:"):
            node.unwrap()
    for node in list(root.traverse(include_text=False)):
        _slim_attrs(node)
    out = (tree.html or "").encode()
    _same_text(raw, out)
    return out


def _slim_attrs(node: LexborNode) -> None:
    attrs = node.attrs
    style = attrs.get("style")
    for name in list(attrs.keys()):
        del attrs[name]
    if style:
        slim = _slim_style(style)
        if slim:
            attrs["style"] = slim


def _same_text(original: bytes, trimmed: bytes) -> None:
    a, b = html_to_doctext(original), html_to_doctext(trimmed)
    if a.text != b.text or a.blocks != b.blocks:
        raise ValueError("trimming changed the document's text or blocks")


def trim_index(raw: bytes) -> bytes:
    """Only the filing index's document tables (what locate.parse_filing_index reads)."""
    tree = LexborHTMLParser(raw)
    tables = [t.html or "" for t in tree.css("table.tableFile")]
    return ("<html><body>" + "".join(tables) + "</body></html>").encode()


async def build(gateway: SecGateway, work: Path, fx: TextFixture) -> tuple[FetchedFiling, str]:
    sub = await gateway.get_json(SUBMISSIONS_URL.format(cik=fx.cik))
    filing = latest_filing(sub, (), fx.accession)
    if filing is None:
        raise SourceError("sec", f"{fx.ticker}: {fx.accession} not in the submissions index")
    fetched = await fetch_filing(gateway, work, filing)
    return fetched, str(sub.get("name") or "")


def fixture_folder(out: Path, fx: TextFixture, form: str) -> Path:
    return out / f"{fx.ticker}-{form.replace('/', '')}"


def write(fetched: FetchedFiling, name: str, fx: TextFixture, out: Path) -> int:
    dest = fixture_folder(out, fx, fetched.filing.form)
    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True)
    total = 0
    meta = {"ticker": fx.ticker, "name": name, "role": fx.role}
    for fname, data in (
        ("fixture.json", orjson.dumps(meta, option=orjson.OPT_INDENT_2)),
        (MANIFEST, fetched.manifest_json()),
    ):
        (dest / fname).write_bytes(data)
        total += len(data)
    for d in fetched.documents:
        data = gzip.compress(trim_html((fetched.folder / d.name).read_bytes()), mtime=0)
        (dest / f"{d.name}.gz").write_bytes(data)
        total += len(data)
    index = fetched.folder / INDEX_FILE
    if index.exists():
        data = gzip.compress(trim_index(index.read_bytes()), mtime=0)
        (dest / f"{INDEX_FILE}.gz").write_bytes(data)
        total += len(data)
    return total


def materialize(fixture: Path, raw_dir: Path) -> Path:
    """Unpack a committed fixture into `raw_dir` as fetch.py would have left it; return the
    filing folder. For tests."""
    manifest = orjson.loads((fixture / MANIFEST).read_bytes())
    f = manifest["filing"]
    folder = raw_dir / "sec-text" / f["cik"] / f["accession"]
    folder.mkdir(parents=True, exist_ok=True)
    shutil.copy(fixture / MANIFEST, folder / MANIFEST)
    for gz in fixture.glob("*.gz"):
        (folder / gz.name.removesuffix(".gz")).write_bytes(gzip.decompress(gz.read_bytes()))
    return folder


async def run(out: Path = FIXTURE_DIR, work: Path | None = None) -> list[tuple[str, int]]:
    """Fetch (into `work`, a temporary folder by default) and write the fixtures."""
    written: list[tuple[str, int]] = []
    with tempfile.TemporaryDirectory() as tmp:
        base = work or Path(tmp)
        async with SecGateway() as gateway:
            fetched = [(fx, *await build(gateway, base, fx)) for fx in FILINGS]
        total = 0
        for fx, f, name in fetched:
            n = write(f, name, fx, out)
            total += n
            written.append((fixture_folder(out, fx, f.filing.form).name, n))
        if total > MAX_TOTAL_BYTES:
            raise ValueError(f"sec-text fixtures are {total:,} bytes, over {MAX_TOTAL_BYTES:,}")
    return written


def run_sync(out: Path = FIXTURE_DIR, work: Path | None = None) -> list[tuple[str, int]]:
    return asyncio.run(run(out, work))
