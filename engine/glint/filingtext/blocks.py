"""HTML to blocks (WT-24 step 2). Pure.

A filing document becomes one plain text, `DocText.text`, and a list of blocks, each a span of
that text. Every offset Glint publishes for a document indexes this text, so an excerpt is always
`text[start:end]`, verbatim.

What "verbatim" means here: the text a reader sees in a browser. Markup is dropped, entities are
decoded, and HTML's own whitespace rule applies (any run of spaces, tabs, newlines and no-break
spaces renders as one space). Characters are never changed otherwise: no case folding, no quote
or dash replacement. Hidden content is left out: `<ix:header>` (inline XBRL's hidden facts),
`display:none`, `<script>`, `<style>`, `<head>`.

Blocks: a paragraph-like element (p, div, li, h1-h6, ...) or a `<br>` ends a block; a table row
is one block, with its non-empty cells joined by a tab. Blocks are joined by one newline.
Each block records whether all its text is bold or italic, and its largest font size, which the
section and heading rules read.
"""

import re
from dataclasses import dataclass

from selectolax.lexbor import LexborHTMLParser, LexborNode

_BLOCK_TAGS = frozenset({
    "address", "article", "aside", "blockquote", "body", "center", "dd", "div", "dl", "dt",
    "figcaption", "figure", "footer", "form", "h1", "h2", "h3", "h4", "h5", "h6", "header",
    "hr", "html", "li", "main", "nav", "ol", "p", "pre", "section", "table", "tbody", "thead",
    "tfoot", "title", "ul", "caption",
})  # fmt: skip
_SKIP_TAGS = frozenset({"script", "style", "head", "ix:header", "noscript", "template"})
_HEADING_TAGS = frozenset({"h1", "h2", "h3", "h4", "h5", "h6"})
_BOLD_TAGS = frozenset({"b", "strong"})
_ITALIC_TAGS = frozenset({"i", "em"})
_WS = re.compile(r"[ \t\n\r\f\v\u00a0\u200b\ufeff]+")
_STYLE_DECL = re.compile(r"([a-z-]+)\s*:\s*([^;]+)", re.IGNORECASE)
_FONT_SIZE = re.compile(r"([\d.]+)\s*(pt|px|em|rem|%)?", re.IGNORECASE)
_BOLD_WEIGHTS = frozenset({"bold", "bolder", "600", "700", "800", "900"})


@dataclass(frozen=True)
class Cell:
    """One non-empty table cell of a row block."""

    start: int
    end: int
    bold: bool
    italic: bool


@dataclass(frozen=True)
class Block:
    start: int
    end: int
    kind: str  # "p" (paragraph-like), "row" (table row), "h" (h1-h6)
    bold: bool  # every character of the block is bold
    italic: bool  # every character of the block is italic
    font_size: float | None  # largest font size in points, when the HTML says
    cells: tuple[Cell, ...] = ()  # for rows: each non-empty cell


@dataclass(frozen=True)
class DocText:
    text: str
    blocks: list[Block]

    def block_text(self, b: Block) -> str:
        return self.text[b.start : b.end]


@dataclass(frozen=True)
class _Style:
    bold: bool = False
    italic: bool = False
    size: float | None = None
    hidden: bool = False


def _font_size_pt(value: str, parent: float | None) -> float | None:
    m = _FONT_SIZE.match(value.strip())
    if m is None:
        return parent
    n, unit = float(m.group(1)), (m.group(2) or "px").lower()
    if unit == "pt":
        return n
    if unit == "px":
        return n * 0.75
    base = parent if parent is not None else 10.0
    if unit in ("em", "rem"):
        return n * base
    return n / 100 * base  # %


def _child_style(node: LexborNode, parent: _Style) -> _Style:
    tag = node.tag or ""
    bold = parent.bold or tag in _BOLD_TAGS or tag in _HEADING_TAGS
    italic = parent.italic or tag in _ITALIC_TAGS
    size, hidden = parent.size, parent.hidden
    style = node.attributes.get("style") if node.attributes else None
    if style:
        for raw_prop, raw in _STYLE_DECL.findall(style):
            prop, value = raw_prop.lower(), raw.strip().lower()
            if prop == "font-weight":
                bold = value in _BOLD_WEIGHTS
            elif prop == "font-style":
                italic = value in ("italic", "oblique")
            elif prop == "font-size":
                size = _font_size_pt(value, parent.size)
            elif prop == "display" and value.startswith("none"):
                hidden = True
            elif prop == "font":  # shorthand: weight, style and size in any order
                words = value.replace("/", " ").split()
                if any(w in _BOLD_WEIGHTS for w in words):
                    bold = True
                if "italic" in words:
                    italic = True
                for w in words:
                    if _FONT_SIZE.fullmatch(w) and w[-1:].isalpha():
                        size = _font_size_pt(w, parent.size)
    return _Style(bold, italic, size, hidden)


class _Builder:
    """Collects runs of text into blocks while walking the tree once."""

    def __init__(self) -> None:
        self.parts: list[str] = []
        self.blocks: list[Block] = []
        self.pos = 0
        # The open block: (text run, bold, italic, size) pieces; cells for a table row.
        self.runs: list[tuple[str, _Style]] = []
        self.cells: list[list[tuple[str, _Style]]] | None = None
        self.kind = "p"

    def add_text(self, text: str, style: _Style) -> None:
        if style.hidden or not text:
            return
        self.runs.append((text, style))

    def end_cell(self) -> None:
        if self.cells is not None:
            self.cells.append(self.runs)
            self.runs = []

    def flush(self) -> None:
        """Close the open block (a paragraph, or a table row's cells), if it has any text."""
        if self.cells is not None:
            self.end_cell()
            groups = self.cells
            kind = "row"
        else:
            groups = [self.runs]
            kind = self.kind
        pieces: list[tuple[str, _Style]] = []
        spans: list[tuple[int, int, bool, bool]] = []  # cell offsets relative to the block
        width = 0
        for runs in groups:
            # Trim each cell (and a paragraph, its only group) before measuring it, so the
            # spans below are final: nothing is removed from the text after this point.
            cell = _trim_edges(_normalize(runs))
            if not cell:
                continue
            if pieces:
                pieces.append(("\t", _Style()))
                width += 1
            cell_len = sum(len(t) for t, _ in cell)
            inked = [s for t, s in cell if t.strip()]
            spans.append((width, width + cell_len, all(s.bold for s in inked),
                          all(s.italic for s in inked)))  # fmt: skip
            width += cell_len
            pieces.extend(cell)
        self.runs = []
        self.cells = [] if self.cells is not None else None
        self.kind = "p"
        if not pieces:
            return
        text = "".join(t for t, _ in pieces)
        chars = [(t, s) for t, s in pieces if t.strip()]
        bold = all(s.bold for _, s in chars)
        italic = all(s.italic for _, s in chars)
        sizes = [s.size for _, s in chars if s.size is not None]
        if self.blocks:
            self.parts.append("\n")
            self.pos += 1
        start = self.pos
        self.parts.append(text)
        self.pos += len(text)
        cells = (
            tuple(Cell(start + a, start + b, bo, it) for a, b, bo, it in spans)
            if kind == "row"
            else ()
        )
        self.blocks.append(
            Block(start, self.pos, kind, bold, italic, max(sizes, default=None), cells)
        )


def _trim_edges(pieces: list[tuple[str, _Style]]) -> list[tuple[str, _Style]]:
    """Drop Unicode spaces (figure, em, thin, ...) at a cell's or paragraph's two ends; inside it
    they stay as written."""
    out = list(pieces)
    while out and not out[0][0].lstrip():
        out.pop(0)
    while out and not out[-1][0].rstrip():
        out.pop()
    if out:
        out[0] = (out[0][0].lstrip(), out[0][1])
        out[-1] = (out[-1][0].rstrip(), out[-1][1])
    return out


def _normalize(runs: list[tuple[str, _Style]]) -> list[tuple[str, _Style]]:
    """Collapse HTML whitespace across runs (one space, none at the ends), keeping each run's
    style."""
    out: list[tuple[str, _Style]] = []
    pending_space = False
    for raw, style in runs:
        collapsed = _WS.sub(" ", raw)
        if not collapsed:
            continue
        if collapsed[0] == " ":
            pending_space = True
            collapsed = collapsed[1:]
        if not collapsed:
            continue
        trailing = collapsed[-1] == " "
        if trailing:
            collapsed = collapsed[:-1]
        if pending_space and out:
            out.append((" ", style))
        out.append((collapsed, style))
        pending_space = trailing
    return out


def html_to_doctext(html: bytes | str) -> DocText:
    """Parse a filing document's HTML into its plain text and blocks."""
    tree = LexborHTMLParser(html)
    root = tree.root
    b = _Builder()
    if root is None:
        return DocText("", [])
    # Iterative walk: (node, style, entering). Exits close blocks, rows and cells.
    stack: list[tuple[LexborNode, _Style, bool]] = [(root, _Style(), True)]
    while stack:
        node, style, entering = stack.pop()
        tag = node.tag or ""
        if not entering:
            if tag in ("td", "th"):
                b.end_cell()
            elif tag == "tr":
                b.flush()
                b.cells = None
            elif tag in _BLOCK_TAGS and b.cells is None:
                b.flush()
            continue
        if tag == "-text":
            b.add_text(node.text_content or "", style)
            continue
        if tag in _SKIP_TAGS or tag.startswith("-"):  # comments, doctype
            continue
        if tag == "br":
            if b.cells is None:
                b.flush()
            else:
                b.runs.append((" ", style))
            continue
        child_style = _child_style(node, style)
        if child_style.hidden:
            continue
        if tag == "tr":
            b.flush()
            b.cells = []
        elif tag in _BLOCK_TAGS and b.cells is None:
            b.flush()
            if tag in _HEADING_TAGS:
                b.kind = "h"
        stack.append((node, style, False))
        children: list[LexborNode] = []
        child = node.child
        while child is not None:
            children.append(child)
            child = child.next
        for c in reversed(children):
            stack.append((c, child_style, True))
    b.flush()
    return DocText("".join(b.parts), b.blocks)
