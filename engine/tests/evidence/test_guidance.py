"""Guidance labels: how units are shown, and grounding of quotes (WT-65 step 5)."""

from pathlib import Path

from hypothesis import assume, given, settings
from hypothesis import strategies as st

from glint.evidence.guidance import (
    CELL_BREAK,
    GuidanceAnswer,
    GuidanceQuote,
    ground,
    locate,
    shown,
    unit_inputs,
)
from glint.evidence.models import GuidanceLabel
from glint.evidence.release import Unit

TEXT = "Outlook for Q4.\nTotal revenue\t$6.80 billion to $6.85 billion\nTax rate\t34.0\t%"
_R1, _R2 = TEXT.index("Total"), TEXT.index("Tax")
U0 = Unit(0, 0, 15, False, None)
U1 = Unit(1, _R1, _R2 - 1, True, (0, 15))
U2 = Unit(2, _R2, len(TEXT), True, (0, 15))


def test_units_are_shown_with_cell_breaks_never_raw_tabs() -> None:
    inputs = unit_inputs("Example", "EX-99.1 of 8-K", [U0, U1, U2], TEXT)
    shown_texts = [u["text"] for u in inputs["units"]]
    assert shown_texts[1] == f"Total revenue{CELL_BREAK}$6.80 billion to $6.85 billion"
    assert shown_texts[2] == f"Tax rate{CELL_BREAK}34.0{CELL_BREAK}%"
    assert all("\t" not in t and "\n" not in t for t in shown_texts)
    s, where = shown("a\tb")
    assert s == "a | b" and where == [0, 1, 1, 1, 2, 3]


def test_a_quote_of_the_shown_text_maps_back_to_exact_offsets() -> None:
    ans = GuidanceAnswer(
        guidance=[
            GuidanceQuote(
                n=1,
                quote="Total revenue | $6.80 billion to $6.85 billion",
                label=GuidanceLabel.ISSUED,
            ),
            GuidanceQuote(n=2, quote="“34.0 | %”", label=GuidanceLabel.ISSUED),
        ]
    )
    kept, dropped = ground(ans, [U0, U1, U2], TEXT)
    assert dropped == []
    assert [TEXT[s.start : s.end] for s in kept] == [
        "Total revenue\t$6.80 billion to $6.85 billion",
        "34.0\t%",
    ]


def test_ground_drops_paraphrase_wrong_unit_unsent_unit_and_duplicates() -> None:
    ans = GuidanceAnswer(
        guidance=[
            GuidanceQuote(n=1, quote="Total revenue $6.80 billion", label=GuidanceLabel.RAISED),
            GuidanceQuote(n=0, quote="Tax rate", label=GuidanceLabel.ISSUED),
            GuidanceQuote(n=9, quote="Outlook", label=GuidanceLabel.ISSUED),
            GuidanceQuote(n=0, quote="Outlook for Q4.", label=GuidanceLabel.ISSUED),
            GuidanceQuote(n=0, quote="Outlook for Q4.", label=GuidanceLabel.RAISED),
        ]
    )
    kept, dropped = ground(ans, [U0, U1, U2], TEXT)
    assert [(TEXT[s.start : s.end], s.label) for s in kept] == [
        ("Outlook for Q4.", GuidanceLabel.ISSUED)
    ]
    assert len(dropped) == 3
    assert dropped[0].startswith("not verbatim in unit 1")
    assert dropped[1].startswith("not verbatim in unit 0")
    assert dropped[2].startswith("unit 9 was not sent")


def test_locate_ignores_only_wrapping_marks() -> None:
    assert locate("“abc”", "xx abc yy") == (3, 6)
    assert locate("ab c", "xx abc yy") is None
    assert locate("", "abc") is None


# --- the round trip, over every fixture release -------------------------------------------------


def _fixture_releases() -> list[tuple[str, list[Unit]]]:
    import tempfile  # noqa: PLC0415 (module-level fixture data, built once)

    from glint.evidence.config import load_config  # noqa: PLC0415
    from glint.evidence.fetch import press_release  # noqa: PLC0415
    from glint.filingtext.fetch import FetchedFiling  # noqa: PLC0415
    from tests.evidence.conftest import unpack_text_fixtures  # noqa: PLC0415

    cfg = load_config()
    out: list[tuple[str, list[Unit]]] = []
    with tempfile.TemporaryDirectory() as tmp:
        names = ("ADBE-8-K-2026-06", "ADBE-8-K-7.01", "ADBE-8-K-2026-09", "AAPL-8-K-2026-07",
                 "AAPL-8-K-2026-11", "LOW-8-K", "NVDA-8-K")  # fmt: skip
        for folder in unpack_text_fixtures(Path(tmp), names).values():
            pr = press_release(FetchedFiling.from_folder(folder), cfg)
            assert pr.doc is not None
            out.append((pr.doc.text, pr.units(cfg)))
    return out


RELEASES = _fixture_releases()


@settings(max_examples=300, deadline=None)
@given(st.data())
def test_any_quote_of_a_shown_unit_round_trips_to_its_offsets(data: st.DataObject) -> None:
    """Take any release, any unit, any piece of the unit as the model is shown it: grounding keeps
    it, and the release's own text at the offsets it returns is shown as exactly that piece."""
    text, units = data.draw(st.sampled_from(RELEASES))
    unit = data.draw(st.sampled_from(units))
    seen, _ = shown(text[unit.start : unit.end])
    a = data.draw(st.integers(0, len(seen) - 1))
    b = data.draw(st.integers(a + 1, len(seen)))
    quote = seen[a:b].strip()
    assume(quote.strip(" |") and quote.strip("\"'“”‘’") == quote)
    ans = GuidanceAnswer(
        guidance=[GuidanceQuote(n=unit.n, quote=quote, label=GuidanceLabel.ISSUED)]
    )
    kept, dropped = ground(ans, units, text)
    assert dropped == [] and len(kept) == 1
    span = kept[0]
    assert unit.start <= span.start < span.end <= unit.end
    # Equal up to a cell break the quote cut in half at either end ("…1,126 |").
    assert shown(text[span.start : span.end])[0].strip(" |") == quote.strip(" |")
    assert text[span.start : span.end] == text[span.start : span.end].strip()
