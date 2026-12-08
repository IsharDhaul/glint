"""The verbatim-quote exemption (WT-54 step 1, WT-30's hand-off): on the research surface, a verdict
phrase inside a word-for-word quote of the inputs is the source speaking, not Glint judging.
Anything outside the quote, and any quote that isn't verbatim, is still checked."""

import json

import pytest
from pydantic import BaseModel

from glint.contracts.config import load_llm
from glint.contracts.enums import LlmSurface, ModelRole
from glint.llm.client import Gateway, source_text
from glint.llm.grounding import GroundingRules, check
from tests.llm.conftest import PROMPT, PURPOSE, Note, Planter

# A filing excerpt with its own quotation marks and a line break, as the digest carries them.
EXCERPT = (
    'We believe our shares are undervalued relative to the "Peer Group".\n'
    "Management may repurchase shares from time to time."
)
INPUTS = {
    "company": "Example Corp (EXMP)",
    "excerpts": [{"section": "Item 5", "text": EXCERPT}],
}
VERDICTS = tuple(load_llm().verdict_phrases)
RULES = GroundingRules(LlmSurface.RESEARCH, VERDICTS, lambda t: t == "EXMP")


class Quoted(BaseModel):
    """A classifier-shaped answer: a label and a quote field (WT-30's `{label, quote}`)."""

    label: str
    quote: str


def reasons(note: str) -> list[str]:
    return check(Note(note=note, conviction=0.4), source_text(INPUTS, None), RULES)


@pytest.mark.parametrize(
    "note",
    [
        'Management wrote "We believe our shares are undervalued" in its annual report.',
        # Curly quotes, with the filing's own straight quotes inside.
        "Item 5 reads “We believe our shares are undervalued relative to the "
        '"Peer Group".” What would show it?',
        # The line break in the filing reads as a space.
        "“We believe our shares are undervalued relative to the "
        '"Peer Group". Management may repurchase shares” is in Item 5.',
        # A quote may open at the start of a later sentence in the same string.
        'Item 5 says "Management may repurchase shares" after "We believe our shares are '
        'undervalued relative to the".',
    ],
    ids=["straight", "curly-with-inner-quotes", "across-a-line-break", "second-sentence"],
)
def test_a_verbatim_quote_may_contain_a_verdict_phrase(note: str) -> None:
    assert reasons(note) == []


@pytest.mark.parametrize(
    "note",
    [
        # The planted verdict outside the quote: the brief's test.
        'Management wrote "We believe our shares are undervalued", and the stock looks undervalued.',
        'The stock is undervalued. Management wrote "Management may repurchase shares".',
        # Not verbatim: one word changed, or the case changed.
        'Management wrote "We believe our stock is undervalued".',
        'Management wrote "we believe our shares are Undervalued".',
        # A scare quote: verbatim, but it says nothing beyond the phrase.
        'The shares are "undervalued".',
        "The shares are “undervalued.”",
        # Verbatim fragments lifted from mid-sentence: Glint's subject, the filing's verdict.
        'The shares "are undervalued".',
        "Overall: “undervalued relative” to peers.",
        # Unquoted, even though every word is in the filing.
        "We believe our shares are undervalued relative to the peer group.",
    ],
    ids=[
        "verdict-outside-quote",
        "verdict-before-quote",
        "word-changed",
        "case-changed",
        "scare-quote",
        "scare-quote-curly",
        "mid-sentence-fragment",
        "mid-sentence-fragment-curly",
        "unquoted-copy",
    ],
)
def test_a_verdict_outside_a_verbatim_quote_is_still_rejected(note: str) -> None:
    assert any('verdict phrase "undervalued"' in r for r in reasons(note))


def test_a_quote_that_is_not_verbatim_is_checked_for_numbers_too() -> None:
    got = reasons('Management wrote "We believe our shares are undervalued by 40%".')
    assert any("invented number 40%" in r for r in got)
    assert any('verdict phrase "undervalued"' in r for r in got)


def test_a_quote_field_is_a_quote_when_it_is_verbatim() -> None:
    src = source_text(INPUTS, None)
    verbatim = Quoted(label="deflected", quote="We believe our shares are undervalued")
    assert check(verbatim, src, RULES) == []
    wrapped = Quoted(label="deflected", quote='"We believe our shares are undervalued"')
    assert check(wrapped, src, RULES) == []
    changed = Quoted(label="deflected", quote="We believe our stock is undervalued")
    assert check(changed, src, RULES) != []
    bare = Quoted(label="deflected", quote="undervalued")
    assert check(bare, src, RULES) != []


def test_other_fields_need_quotation_marks() -> None:
    """A verbatim copy without quotation marks reads as Glint's own words, so it is checked."""
    answer = Note(note="We believe our shares are undervalued", conviction=0.4)
    assert check(answer, source_text(INPUTS, None), RULES) != []


def test_a_quote_must_come_from_one_input_string() -> None:
    """Two strings from different fields joined into one "quote" aren't a quote of either."""
    inputs = {"a": "Some say the shares are undervalued", "b": "by the market"}
    note = Note(note='"the shares are undervalued by the market"', conviction=0.4)
    assert check(note, source_text(inputs, None), RULES) != []
    # Nor is a curly quote that carries the JSON between the two strings along with it.
    stitched = Note(
        note='“Some say the shares are undervalued",\n  "b": "by the market”', conviction=0.4
    )
    assert check(stitched, source_text(inputs, None), RULES) != []


def test_a_quote_field_may_start_mid_sentence() -> None:
    """An evidence span is a quote by its field's name, so it needn't open a sentence; it still
    says more than the phrase."""
    src = source_text(INPUTS, None)
    span = Quoted(label="deflected", quote="our shares are undervalued relative to the")
    assert check(span, src, RULES) == []


def test_the_fund_surface_is_unchanged() -> None:
    fund = GroundingRules(LlmSurface.FUND, VERDICTS, lambda t: t == "EXMP")
    answer = Note(note="The stock looks undervalued.", conviction=0.4)
    assert check(answer, source_text(INPUTS, None), fund) == []


def test_a_quoted_answer_is_grounded_first_time_through_the_gateway(
    gateway: Gateway, plant: Planter
) -> None:
    text = json.dumps(
        {"note": 'Management wrote "We believe our shares are undervalued".', "conviction": 0.4}
    )
    plant(text, inputs=INPUTS)
    result = gateway.complete(
        purpose=PURPOSE,
        prompt=PROMPT,
        inputs=INPUTS,
        schema=Note,
        model_role=ModelRole.REASONING,
        surface=LlmSurface.RESEARCH,
        tickers=lambda t: t == "EXMP",
    )
    assert result.ok and result.grounding is not None
    assert result.grounding.passed and result.grounding.attempts == 1
