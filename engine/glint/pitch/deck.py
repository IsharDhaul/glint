# python-pptx ships no type information.
# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportUnknownParameterType=false, reportMissingParameterType=false, reportMissingTypeStubs=false
"""The pitch as a PowerPoint deck (WT-32), laid out the way an analyst's stock pitch is.

The order follows the usual buy-side pitch: a recommendation cover with the price and the size,
the thesis with a revenue exhibit, the company against its peers, valuation, risks, sizing, then
sources. Every exhibit has a source line and every slide a footer, as in a bank's pitch book.
The look is Dune's paper (docs/design/DUNE.md §3): sand pages, dark ink, bronze and copper
bars, serif titles.

A deck is an export of the digest (PLAN.md D13). Every figure on a slide is one of the report's
claims, written exactly as the digest displays it, so the deck can't state a number the report
doesn't. Flag questions and the peer rule are the build's own text. Sizing comes from the limit
checker. The only words a model wrote are a section's `text` (WT-54), shown above its exhibit
and checked before they were stored: every figure in them is one of the report's. A section
without words and without figures is listed as not written yet, never filled with a sentence.
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass
from io import BytesIO
from typing import Any

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Inches, Pt

from glint.agents.inputs import claims_view
from glint.contracts.enums import Direction
from glint.contracts.pitch import Pitch, PitchSection
from glint.contracts.research import ResearchReport
from glint.llm import format as fmt
from glint.pitch.writer import WRITTEN
from glint.research.digest import Digest, Figure

# Dune's paper row (docs/design/DUNE.md §3), the same four colours as the web's pitch slide:
# a sand ground, dark ink, and two bars, bronze and copper. Copper is 2.3:1 on sand, so it is a
# fill only (the latest bar, rules); text that needs the accent is bronze (5.6:1).
PAPER = RGBColor(0xED, 0xE3, 0xCF)
INK = RGBColor(0x1C, 0x16, 0x11)
BRONZE = RGBColor(0x7A, 0x4E, 0x2A)
COPPER = RGBColor(0xC9, 0x8A, 0x52)
# Tints of the four, never new hues: ink at 6%, 20% and 72% over the paper.
PANEL = RGBColor(0xE0, 0xD7, 0xC4)
RULE = RGBColor(0xC3, 0xBA, 0xA9)
SOFT = RGBColor(0x57, 0x4F, 0x46)  # 6.3:1 on paper, 5.6:1 on a panel
# The cover is the paper inverted: an ink ground, paper text, the copper accent (6.2:1 on ink).
COVER = INK
COVER_TEXT = PAPER
COVER_SOFT = RGBColor(0xB2, 0xAA, 0x9A)  # paper at 72% over ink, 7.8:1

# Fonts every copy of PowerPoint, Keynote and Google Slides has.
SERIF = "Georgia"
SANS = "Arial"

WIDTH, HEIGHT = 13.333, 7.5
LEFT, RIGHT = 0.7, WIDTH - 0.7
TOP = 1.95  # where a slide's exhibits start, under the title rule
BOTTOM = 6.42  # where they must end, above the source line
PROSE_PT = 12.5  # a section's words, in the serif
PROSE_CHARS = 130  # characters a line of words holds across the slide at PROSE_PT (an estimate)

MAX_LINES = 9  # figures per slide in the terminal view; the rest are counted
TILES = 6  # figures a slide shows as tiles
PLOT_MIN = 0.6  # inches the tallest bar needs to read as a chart
FLAGS = 3  # flags the risks slide shows
FILINGS = 10  # filings the sources slide lists

NO_PROSE = "No narrative: this pitch was made without a model. The figures are the case."
WORDS = (
    "The words on each slide are a model's argument for one side, checked before they were"
    " kept: every figure in them is one of the report's. They are not facts."
)
NO_WORDS = "No words, because the model's failed Glint's checks or couldn't be written:"
SYNTHETIC = "Synthetic data: not a real company"

# What each slide's exhibit is, said plainly under the section's name. Fixed text, not a claim.
SUBTITLES = {
    "thesis": "Growth, margins and returns",
    "variant_view": "Against its peers",
    "valuation": "What the price is paid for",
    "risks": "Questions the filings raise",
    "sizing": "What the mandate allows",
}

# Shape names: a test reads every number in the deck and needs to tell a figure from furniture.
CHROME = "glint:chrome"  # footers, page numbers, dates and ids of the deck itself
AXIS = "glint:axis"  # fiscal years under a chart, from the claims' own period ends
SOURCES = "glint:sources"  # accessions, filing dates, build and report ids
PROSE = "glint:prose"  # a section's words, written by the model and checked (WT-54)


def side(direction: Direction) -> str:
    return "Long" if direction is Direction.LONG else "Short"


def sizing_lines(pitch: Pitch) -> list[str]:
    s = pitch.sizing
    if s is None:
        return ["No fund to size against: start one with `glint fund init`."]
    if not s.fund_can_act:
        return [
            "The fund can't act on this pitch:"
            f" mandate version {s.mandate_version} allows no shorts."
        ]
    return [
        f"Largest size every limit allows: {fmt.format_frac(s.max_size)} of the fund.",
        f"Checked against mandate version {s.mandate_version}."
        " The mandate is checked again when an order is decided.",
    ]


def slide_lines(pitch: Pitch, report: ResearchReport, digest: Digest) -> dict[str, list[str]]:
    """Each section's lines for the terminal: `label: value` per claim, from the digest."""
    shown = claims_view(digest)
    by_id = {c.id: c for c in report.claims}
    out: dict[str, list[str]] = {}
    for s in pitch.sections:
        if s.key == "sizing":
            out[s.key] = sizing_lines(pitch)
            continue
        lines = [shown[by_id[i].key] for i in s.claim_ids if i in by_id and by_id[i].key in shown]
        more = len(lines) - MAX_LINES
        out[s.key] = lines[:MAX_LINES] + ([f"And {more} more in the report."] if more > 0 else [])
    return out


def section_figures(
    sections: Sequence[PitchSection], report: ResearchReport, digest: Digest
) -> dict[str, list[Figure]]:
    """Each section's figures: the digest's figure for every claim the section holds."""
    by_key = {f.key: f for f in digest.figures() if f.value is not None}
    by_id = {c.id: c.key for c in report.claims}
    return {
        s.key: [by_key[by_id[i]] for i in s.claim_ids if by_id.get(i) in by_key] for s in sections
    }


def unwritten(pitch: Pitch) -> list[PitchSection]:
    """Sections with neither words nor figures: arguments nobody has written yet."""
    return [s for s in pitch.sections if s.key != "sizing" and not s.text and not s.claim_ids]


def wordless(pitch: Pitch) -> list[PitchSection]:
    """Sections the model was asked to write whose words weren't used (they failed a check or
    couldn't be written). Empty for a plain pitch, where no section was asked for."""
    if pitch.prompt_version is None:
        return []
    return [s for s in pitch.sections if s.key in WRITTEN and not s.text]


# --- Drawing ----------------------------------------------------------------------------------


@dataclass(frozen=True)
class Run:
    text: str
    size: float
    colour: RGBColor = INK
    bold: bool = False
    font: str = SANS
    after: float = 0  # points of space after the paragraph


Box = tuple[float, float, float, float]  # left, top, width, height in inches


def _cap(label: str) -> str:
    """A label with its first letter upper-case (some digest labels are lower-case ids)."""
    return label[:1].upper() + label[1:]


def _text(
    slide: Any,
    box: Box,
    runs: list[Run],
    *,
    name: str | None = None,
    align: Any = PP_ALIGN.LEFT,
    anchor: Any = MSO_ANCHOR.TOP,
) -> None:
    left, top, width, height = box
    shape = slide.shapes.add_textbox(Inches(left), Inches(top), Inches(width), Inches(height))
    if name:
        shape.name = name
    frame = shape.text_frame
    frame.word_wrap = True
    frame.vertical_anchor = anchor
    frame.margin_left = frame.margin_right = frame.margin_top = frame.margin_bottom = 0
    for i, r in enumerate(runs):
        para = frame.paragraphs[0] if i == 0 else frame.add_paragraph()
        para.alignment = align
        para.space_after = Pt(r.after)
        run = para.add_run()
        run.text = r.text
        run.font.size = Pt(r.size)
        run.font.bold = r.bold
        run.font.name = r.font
        run.font.color.rgb = r.colour


def _rect(slide: Any, box: Box, fill: RGBColor) -> None:
    left, top, width, height = box
    shape = slide.shapes.add_shape(
        MSO_SHAPE.RECTANGLE, Inches(left), Inches(top), Inches(width), Inches(height)
    )
    shape.fill.solid()
    shape.fill.fore_color.rgb = fill
    shape.line.fill.background()
    style = shape._element.find(qn("p:style"))  # the template's style gives every shape a shadow
    if style is not None:
        shape._element.remove(style)


def _hairline(slide: Any, left: float, top: float, width: float, colour: RGBColor = RULE) -> None:
    _rect(slide, (left, top, width, 0.012), colour)


def _tiles(slide: Any, box: Box, figures: list[Figure], cols: int) -> None:
    """Figures as tiles: the value large in the serif, its label under it, a hairline above. As
    many rows as the box's height holds, none if the words above leave no room (a tile never
    overlaps the source line); the rest stay in the report, which the source line names."""
    left, top, width, height = box
    gap, row_h = 0.35, 1.45
    w = (width - gap * (cols - 1)) / cols
    rows = int(height // row_h)
    for i, f in enumerate(figures[: rows * cols]):
        x, y = left + (i % cols) * (w + gap), top + (i // cols) * row_h
        _hairline(slide, x, y, w)
        _text(slide, (x, y + 0.16, w, 0.6), [Run(f.display, 30, INK, font=SERIF)])
        _text(slide, (x, y + 0.82, w, 0.5), [Run(_cap(f.label), 11.5, SOFT)])


def _bars(slide: Any, box: Box, title: str, points: list[Figure]) -> None:
    """A column exhibit drawn as shapes, so each bar's label is the digest's own display. The
    latest year is gold. Not drawn when the box leaves the bars less than PLOT_MIN to rise in
    (long words above it); the figures stay in the report."""
    left, top, width, height = box
    plot_top, base = top + 0.75, top + height - 0.45
    if base - plot_top < PLOT_MIN:
        return
    _text(slide, (left, top, width, 0.3), [Run(title, 12, INK, bold=True)])
    peak = max(abs(f.value or 0.0) for f in points) or 1.0
    slot = width / len(points)
    bar_w = min(slot * 0.62, 1.1)
    for i, f in enumerate(points):
        h = max((abs(f.value or 0.0) / peak) * (base - plot_top), 0.02)
        x = left + i * slot + (slot - bar_w) / 2
        _rect(slide, (x, base - h, bar_w, h), COPPER if i == len(points) - 1 else BRONZE)
        _text(
            slide,
            (left + i * slot, base - h - 0.3, slot, 0.26),
            [Run(f.display, 11, INK, bold=True)],
            align=PP_ALIGN.CENTER,
        )
        year = f"FY{f.period_end.year}" if f.period_end else ""
        _text(
            slide,
            (left + i * slot, base + 0.08, slot, 0.26),
            [Run(year, 10.5, SOFT)],
            name=AXIS,
            align=PP_ALIGN.CENTER,
        )
    _rect(slide, (left, base, width, 0.015), INK)


def _table(slide: Any, box: Box, header: list[str], rows: list[list[str]]) -> None:
    """A real PowerPoint table (it stays editable): forest header, banded rows, figures right."""
    left, top, width, _ = box
    row_h = 0.46
    shape = slide.shapes.add_table(
        len(rows) + 1,
        len(header),
        Inches(left),
        Inches(top),
        Inches(width),
        Inches(row_h * (len(rows) + 1)),
    )
    table = shape.table
    first = width * 0.4
    for c in range(len(header)):
        table.columns[c].width = Inches(first if c == 0 else (width - first) / (len(header) - 1))
    for r, cells in enumerate([header, *rows]):
        table.rows[r].height = Inches(row_h)
        for c, text in enumerate(cells):
            cell = table.cell(r, c)
            cell.fill.solid()
            cell.fill.fore_color.rgb = BRONZE if r == 0 else (PANEL if r % 2 == 0 else PAPER)
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            cell.margin_left = cell.margin_right = Inches(0.14)
            para = cell.text_frame.paragraphs[0]
            para.alignment = PP_ALIGN.LEFT if c == 0 else PP_ALIGN.RIGHT
            run = para.add_run()
            run.text = text
            run.font.name = SANS
            run.font.size = Pt(11 if r == 0 else 13)
            run.font.bold = r == 0 or c == 1
            run.font.color.rgb = PAPER if r == 0 else INK


def _rows(slide: Any, box: Box, title: str, figures: list[Figure], note: str | None) -> None:
    """A panel of label and value rows (the DCF's assumptions and results). As many rows as the
    box's height holds under the title and above the note; none, and no panel, if it holds
    none. The rest stay in the report."""
    left, top, width, box_h = box
    foot = 0.85 if note else 0.2
    figures = figures[: max(0, int((box_h - 0.75 - foot) / 0.44 + 1e-9))]  # 8.0 not 7.999
    if not figures:
        return
    height = 0.75 + 0.44 * len(figures) + foot
    _rect(slide, (left, top, width, height), PANEL)
    _text(slide, (left + 0.3, top + 0.25, width - 0.6, 0.3), [Run(title, 12, INK, bold=True)])
    y = top + 0.75
    for f in figures:
        _hairline(slide, left + 0.3, y, width - 0.6)
        label = f"{_cap(f.label)} (a choice)" if f.choice else _cap(f.label)
        _text(slide, (left + 0.3, y + 0.1, width - 2.1, 0.3), [Run(label, 11.5, SOFT)])
        _text(
            slide,
            (left + width - 1.8, y + 0.07, 1.5, 0.3),
            [Run(f.display, 13, INK, bold=True)],
            align=PP_ALIGN.RIGHT,
        )
        y += 0.44
    if note:
        _text(slide, (left + 0.3, y + 0.15, width - 0.6, 0.55), [Run(note, 10.5, SOFT)])


class _Deck:
    def __init__(self, pitch: Pitch, report: ResearchReport, digest: Digest) -> None:
        self.pitch, self.report, self.digest = pitch, report, digest
        self.figures = section_figures(pitch.sections, report, digest)
        self.name = digest.company.display_name or digest.company.name or pitch.ticker
        self.call = f"{side(pitch.direction)} {pitch.ticker}"
        self.synthetic = digest.company.kind == "synthetic"
        self.prs = Presentation()
        self.prs.slide_width, self.prs.slide_height = Inches(WIDTH), Inches(HEIGHT)
        self.pages = 0

    def _blank(self, fill: RGBColor) -> Any:
        slide = self.prs.slides.add_slide(self.prs.slide_layouts[6])
        bg = slide.background.fill
        bg.solid()
        bg.fore_color.rgb = fill
        self.pages += 1
        return slide

    def _source_line(self) -> str:
        d = self.digest
        prices = f", prices at the close of {d.as_of_prices.isoformat()}" if d.as_of_prices else ""
        return (
            f"Sources: SEC filings as listed on the last slide{prices}, Glint build {d.build_id}."
        )

    def page(self, section: PitchSection | None, title: str, *, sourced: bool = True) -> Any:
        """A paper slide with the pitch-book furniture: kicker, title, rule, source, footer."""
        slide = self._blank(PAPER)
        _text(
            slide,
            (LEFT, 0.5, 8, 0.25),
            [Run(f"{self.call}, {self.name}", 11, BRONZE, bold=True)],
            name=CHROME,
        )
        heading = title
        if section is not None and section.key in SUBTITLES:
            heading = f"{title}: {SUBTITLES[section.key].lower()}"
        _text(slide, (LEFT, 0.8, RIGHT - LEFT, 0.7), [Run(heading, 30, INK, font=SERIF)])
        _rect(slide, (LEFT, 1.58, RIGHT - LEFT, 0.012), INK)
        _rect(slide, (LEFT, 1.56, 0.65, 0.045), COPPER)
        if self.synthetic:
            _text(
                slide,
                (RIGHT - 3.6, 0.5, 3.6, 0.25),
                [Run(SYNTHETIC, 10, BRONZE, bold=True)],
                name=CHROME,
                align=PP_ALIGN.RIGHT,
            )
        if sourced:
            _text(
                slide,
                (LEFT, 6.52, RIGHT - LEFT, 0.25),
                [Run(self._source_line(), 9, SOFT)],
                name=SOURCES,
            )
        _hairline(slide, LEFT, 6.9, RIGHT - LEFT)
        _text(slide, (LEFT, 7.0, 1.2, 0.3), [Run("Glint", 13, INK, bold=True, font=SERIF)])
        _text(
            slide,
            (RIGHT - 1, 7.04, 1, 0.25),
            [Run(str(self.pages), 10, INK, bold=True)],
            name=CHROME,
            align=PP_ALIGN.RIGHT,
        )
        return slide

    def _lead(self, slide: Any, section: PitchSection) -> float:
        """A section's words, when it has any, above its exhibit. Returns where exhibits start:
        the box is as tall as the words need at PROSE_PT, so the exhibit under it moves down."""
        if not section.text:
            return TOP
        paras = [p.strip() for p in section.text.split("\n\n") if p.strip()]
        lines = sum(math.ceil(len(p) / PROSE_CHARS) for p in paras)
        height = lines * PROSE_PT * 1.25 / 72 + 0.08 * (len(paras) - 1)
        _text(
            slide,
            (LEFT, TOP, RIGHT - LEFT, height),
            [Run(p, PROSE_PT, INK, font=SERIF, after=5) for p in paras],
            name=PROSE,
        )
        return TOP + height + 0.3

    # --- Slides -------------------------------------------------------------------------------

    def cover(self) -> None:
        """The recommendation up front: the call, the company, the price and the size."""
        p, d = self.pitch, self.digest
        slide = self._blank(COVER)
        _text(slide, (LEFT, 0.6, 3, 0.5), [Run("Glint", 24, COVER_TEXT, bold=True, font=SERIF)])
        if self.synthetic:
            _text(
                slide,
                (RIGHT - 4, 0.72, 4, 0.3),
                [Run(SYNTHETIC, 11, COPPER, bold=True)],
                name=CHROME,
                align=PP_ALIGN.RIGHT,
            )
        _text(slide, (LEFT, 2.0, 11, 0.4), [Run("Stock pitch", 14, COPPER, bold=True)])
        _text(
            slide, (LEFT, 2.4, 11.9, 1.3), [Run(self.call, 66, COVER_TEXT, font=SERIF)], name=CHROME
        )
        _rect(slide, (LEFT, 3.75, 1.1, 0.04), COPPER)
        _text(slide, (LEFT, 3.95, 11.9, 0.5), [Run(self.name, 22, COVER_SOFT)], name=CHROME)

        by_key = {f.key: f for f in self.figures.get("valuation", [])}
        facts = [
            (f.label, f.display)
            for k in ("metric.price", "metric.market_cap", "metric.pe_ttm")
            if (f := by_key.get(k)) is not None
        ]
        if p.sizing is not None and p.sizing.fund_can_act:
            facts.append(("Largest size the mandate allows", fmt.format_frac(p.sizing.max_size)))
        elif p.sizing is not None:
            facts.append(("The fund can't act: its mandate allows none", "No shorts"))
        if facts:
            w = (RIGHT - LEFT) / 4
            for i, (label, value) in enumerate(facts):
                x = LEFT + i * w
                _rect(slide, (x, 5.0, w - 0.3, 0.012), COVER_SOFT)
                _text(slide, (x, 5.15, w - 0.3, 0.55), [Run(value, 26, COVER_TEXT, font=SERIF)])
                _text(slide, (x, 5.72, w - 0.3, 0.3), [Run(label, 11, COVER_SOFT)])
        made = f"Made {p.created_at.date().isoformat()} from research report {p.report_id}"
        _text(
            slide,
            (LEFT, 6.75, 9.5, 0.5),
            [
                Run(f"{made}, Glint build {d.build_id}.", 10, COVER_SOFT),
            ],
            name=CHROME,
        )

    def thesis(self, s: PitchSection) -> None:
        slide = self.page(s, s.title)
        top = self._lead(slide, s)
        figures = self.figures[s.key]
        revenue = [f for f in figures if f.key.startswith("history.revenue_ttm.")]
        tiles = [f for f in figures if not f.key.startswith("history.")][:TILES]
        if len(revenue) >= 2:
            _tiles(slide, (LEFT, top, 5.9, BOTTOM - top), tiles, 2)
            _bars(slide, (7.2, top, RIGHT - 7.2, 6.3 - top), "Revenue by fiscal year", revenue)
        else:
            _tiles(slide, (LEFT, top, RIGHT - LEFT, BOTTOM - top), tiles, 3)

    def variant_view(self, s: PitchSection) -> None:
        slide = self.page(s, s.title)
        top = self._lead(slide, s)
        comps = self.digest.valuation.comps
        shown = {f.key for f in self.figures[s.key]}
        rows: list[list[str]] = []
        if comps is not None:
            for group in comps.metrics:
                cells = {f.key.rsplit(".", 1)[-1]: f for f in group.figures}
                if not any(f.key in shown for f in group.figures) or "company" not in cells:
                    continue
                label = cells["company"].label.removesuffix(", this company")
                rows.append(
                    [
                        label,
                        *(
                            cells[k].display if k in cells else "—"
                            for k in ("company", "median", "percentile")
                        ),
                    ]
                )
        if s.text:  # words above the table: keep the rows that fit above the peer note
            rows = rows[: max(1, int((BOTTOM - 0.75 - top) // 0.46) - 1)]
        if rows:
            _table(
                slide,
                (LEFT, top, RIGHT - LEFT, 3.0),
                ["Measure", self.pitch.ticker, "Peer median", "Percentile among peers"],
                rows,
            )
        if comps is not None:
            y = top + 0.46 * (len(rows) + 1) + 0.3
            _text(
                slide,
                (LEFT, y, RIGHT - LEFT, 0.6),
                [
                    Run(f"Peers: {comps.peer_rule}.", 11, SOFT, after=3),
                    Run(
                        "n/m: not meaningful (a denominator at or below zero). —: missing.",
                        11,
                        SOFT,
                    ),
                ],
                name=SOURCES,
            )

    def valuation(self, s: PitchSection) -> None:
        slide = self.page(s, s.title)
        top = self._lead(slide, s)
        figures = self.figures[s.key]
        _tiles(
            slide,
            (LEFT, top, 5.9, BOTTOM - top),
            [f for f in figures if f.key.startswith("metric.")][:TILES],
            2,
        )
        dcf = self.digest.valuation.dcf
        if dcf is None:
            return
        rows = [
            *dcf.assumptions,
            *(f for f in dcf.result if f.value is not None),
            *(f for f in dcf.inputs if f.value is not None),
        ]
        missing = dcf.note is not None and not any(f.value is not None for f in dcf.result)
        note = (
            "No DCF value: the filings lack an input it needs. The assumptions are the"
            " config's defaults."
            if missing
            else None
        )
        _rows(slide, (7.2, top, RIGHT - 7.2, BOTTOM - top), "Discounted cash flow", rows[:8], note)

    def risks(self, s: PitchSection) -> None:
        slide = self.page(s, s.title)
        top = self._lead(slide, s)
        flags = self.digest.flags
        # As many flags as fit above "And N more" (none if the words leave no room for one).
        fit = max(0, min(FLAGS, int((BOTTOM - 0.35 - top) // 1.35)))
        y = top
        for flag in flags[:fit]:
            _rect(slide, (LEFT, y, 0.06, 1.05), COPPER)
            evidence = ", ".join(
                f"{_cap(e.label)} {e.display}" for e in flag.evidence if e.value is not None
            )
            _text(
                slide,
                (LEFT + 0.3, y, 6.0, 1.1),
                [Run(flag.question, 15, INK, font=SERIF, after=5), Run(evidence, 11.5, SOFT)],
            )
            y += 1.35
        if not flags:
            _text(
                slide,
                (LEFT, y, 6.0, 0.5),
                [Run("This build raises no flags.", 15, INK, font=SERIF)],
            )
        elif len(flags) > fit:
            _text(
                slide,
                (LEFT + 0.3, y, 6.0, 0.3),
                [Run(f"And {len(flags) - fit} more in the report.", 11.5, SOFT)],
                name=CHROME,
            )
        balance = [f for f in self.figures[s.key] if f.key.startswith("metric.")][:TILES]
        _tiles(slide, (7.2, top, RIGHT - 7.2, BOTTOM - top), balance, 2)

    def sizing(self, s: PitchSection) -> None:
        slide = self.page(s, s.title, sourced=False)
        p = self.pitch.sizing
        lines = sizing_lines(self.pitch)
        if p is not None and p.fund_can_act:
            _text(
                slide,
                (LEFT, TOP + 0.2, 6, 1.5),
                [Run(fmt.format_frac(p.max_size), 88, INK, font=SERIF)],
            )
            _text(
                slide,
                (LEFT, TOP + 1.9, 8, 0.5),
                [Run("of the fund is the largest size every limit allows.", 18, INK, font=SERIF)],
            )
            rest = lines[1:]
        else:
            _text(slide, (LEFT, TOP + 0.3, 10, 1.4), [Run(lines[0], 26, INK, font=SERIF)])
            rest = lines[1:]
        _rect(slide, (LEFT, 4.75, RIGHT - LEFT, 1.45), PANEL)
        _text(
            slide,
            (LEFT + 0.3, 4.95, RIGHT - LEFT - 0.6, 1.1),
            [
                *(Run(line, 12, INK, after=4) for line in rest),
                Run(
                    "The size is worked out by the limit checker from the mandate and the fund's"
                    " holdings at its last session. No model sets it, and a pitch decides nothing:"
                    " only the fund's agents do, inside the mandate.",
                    12,
                    SOFT,
                ),
            ],
        )

    def generic(self, s: PitchSection) -> None:
        """A section this module has no exhibit for: its words, then its figures as tiles."""
        slide = self.page(s, s.title)
        top = self._lead(slide, s)
        _tiles(slide, (LEFT, top, RIGHT - LEFT, BOTTOM - top), self.figures[s.key][:TILES], 3)

    def sources(self) -> None:
        """Where the numbers come from, and what this deck doesn't hold yet."""
        p, d = self.pitch, self.digest
        slide = self.page(None, "Sources and method", sourced=False)
        used = {f.key for figs in self.figures.values() for f in figs}
        filings: dict[str, str] = {}
        for f in d.figures():
            if f.key in used and f.accession and f.accession not in filings:
                filings[f.accession] = f.filed.isoformat() if f.filed else ""
        runs = [Run("Where the figures come from", 12, INK, bold=True, after=6)]
        for accession, filed in list(filings.items())[:FILINGS]:
            when = f", filed {filed}" if filed else ""
            runs.append(Run(f"SEC filing {accession}{when}", 11, INK, after=3))
        if len(filings) > FILINGS:
            runs.append(Run(f"And {len(filings) - FILINGS} more in the report.", 11, SOFT, after=3))
        if d.as_of_prices:
            runs.append(
                Run(
                    f"Prices at the close of {d.as_of_prices.isoformat()}"
                    " (market data, a second tier of source)",
                    11,
                    INK,
                    after=3,
                )
            )
        runs += [
            Run(f"Metrics and valuation computed by Glint, build {d.build_id}", 11, INK, after=3),
            Run(f"Research report {p.report_id}; pitch {p.id}", 11, INK, after=3),
        ]
        _text(slide, (LEFT, TOP, 6.0, 4.3), runs, name=SOURCES)

        notes = [
            Run("How to read this deck", 12, INK, bold=True, after=6),
            Run(
                "Every figure is one of the research report's, shown as the report shows"
                " it. The deck adds no number of its own.",
                11,
                INK,
                after=6,
            ),
        ]
        if not p.prompt_version:
            notes.append(Run(NO_PROSE, 11, INK, after=6))
        else:
            notes.append(Run(WORDS, 11, INK, after=6))
            if empty := wordless(p):
                names = ", ".join(s.title for s in empty)
                notes.append(Run(f"{NO_WORDS} {names}.", 11, INK, after=6))
        missing = unwritten(p)
        if missing:
            names = ", ".join(s.title for s in missing)
            notes.append(
                Run(
                    f"Not written yet: {names}. These are arguments in words, and"
                    " nobody has written them, so they have no slide.",
                    11,
                    INK,
                    after=6,
                )
            )
        notes.append(Run("A pitch argues a case. It is not a decision and not advice.", 11, SOFT))
        _rect(slide, (7.2, TOP, RIGHT - 7.2, 0.75 + 0.48 * len(notes)), PANEL)
        _text(slide, (7.5, TOP + 0.25, RIGHT - 7.8, 3.8), notes)

    def build(self) -> bytes:
        self.cover()
        draw = {
            "thesis": self.thesis,
            "variant_view": self.variant_view,
            "valuation": self.valuation,
            "risks": self.risks,
            "sizing": self.sizing,
        }
        skip = {s.key for s in unwritten(self.pitch)}
        for s in self.pitch.sections:
            if s.key not in skip:
                draw.get(s.key, self.generic)(s)
        self.sources()
        out = BytesIO()
        self.prs.save(out)
        return out.getvalue()


def build_deck(pitch: Pitch, report: ResearchReport, digest: Digest) -> bytes:
    return _Deck(pitch, report, digest).build()
