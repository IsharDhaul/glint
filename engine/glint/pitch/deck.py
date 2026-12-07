# python-pptx ships no type information.
# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportUnknownParameterType=false, reportMissingParameterType=false, reportMissingTypeStubs=false
"""The pitch as a PowerPoint deck (WT-32): one slide per section, in the light Assay palette.

A deck is an export of the digest (PLAN.md D13). Every figure on a slide is a claim from the
pitch's report, written as the digest displays it (`label: value`), so the deck can't state a
number the report doesn't. Sizing lines come from the limit checker. A section without prose
says so: the deck never invents a sentence.
"""

from io import BytesIO
from typing import Any

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.util import Inches, Pt

from glint.agents.inputs import claims_view
from glint.contracts.enums import Direction
from glint.contracts.pitch import Pitch
from glint.contracts.research import ResearchReport
from glint.llm import format as fmt
from glint.research.digest import Digest

INK = RGBColor(0x1F, 0x24, 0x21)
SOFT = RGBColor(0x55, 0x5E, 0x58)
PAPER = RGBColor(0xFA, 0xF8, 0xF2)
MAX_LINES = 9  # figures per slide; the rest are counted, never dropped silently

NO_PROSE = "No narrative: this pitch was made without a model. The figures below are the case."
DISCLAIMER = "Educational tool. Not investment advice. Paper money only."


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
    """Each section's lines, as the deck shows them: `label: value` per claim, from the digest."""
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


Line = tuple[str, int, RGBColor, bool]  # text, size in points, colour, bold


def _text(slide: Any, box: tuple[float, float, float, float], lines: list[Line]) -> None:
    left, top, width, height = box
    frame = slide.shapes.add_textbox(
        Inches(left), Inches(top), Inches(width), Inches(height)
    ).text_frame
    frame.word_wrap = True
    for i, (text, size, colour, bold) in enumerate(lines):
        para = frame.paragraphs[0] if i == 0 else frame.add_paragraph()
        run = para.add_run()
        run.text = text
        run.font.size = Pt(size)
        run.font.bold = bold
        run.font.color.rgb = colour
        para.space_after = Pt(6)


def build_deck(pitch: Pitch, report: ResearchReport, digest: Digest) -> bytes:
    deck = Presentation()
    deck.slide_width, deck.slide_height = Inches(13.333), Inches(7.5)
    blank = deck.slide_layouts[6]
    lines = slide_lines(pitch, report, digest)

    def new_slide() -> Any:
        slide = deck.slides.add_slide(blank)
        fill = slide.background.fill
        fill.solid()
        fill.fore_color.rgb = PAPER
        _text(slide, (0.7, 6.85, 12, 0.4), [(DISCLAIMER, 10, SOFT, False)])
        return slide

    cover = new_slide()
    _text(cover, (0.7, 2.4, 12, 2.5), [
        (f"{side(pitch.direction)} {pitch.ticker}", 44, INK, True),
        (digest.company.name or pitch.ticker, 22, SOFT, False),
        ("A pitch made from the research report. Every figure is the report's.", 14, SOFT, False),
    ])  # fmt: skip
    for s in pitch.sections:
        slide = new_slide()
        _text(slide, (0.7, 0.6, 12, 1.0), [(s.title, 30, INK, True)])
        body: list[Line] = []
        if s.key != "sizing":
            body.append((s.text or NO_PROSE, 14, INK if s.text else SOFT, False))
        body += [(line, 16, INK, False) for line in lines[s.key]]
        _text(slide, (0.7, 1.7, 11.9, 5.0), body)
    out = BytesIO()
    deck.save(out)
    return out.getvalue()
