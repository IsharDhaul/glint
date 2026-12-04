"""Grounding: invented numbers, invented tickers and verdicts are rejected, retried once, then the
plain view (WT-21 acceptance). The rules themselves are tested on the pure `check`."""

import json

import pytest
from pydantic import BaseModel

from glint.contracts.config import load_llm
from glint.contracts.enums import LlmSurface, ModelRole
from glint.llm.client import Completion, Gateway, PlainReason, source_text
from glint.llm.grounding import GroundingRules, check, figures
from tests.llm.conftest import PROMPT, PURPOSE, Note, Planter

INPUTS = {
    "company": "Example Corp (EXMP)",
    "figures": {"revenue_ttm": "$1.24B", "roic": "15.2%", "net_debt": "−$3.40B"},
    "filed": "2026-02-01",
}
KNOWN = {"EXMP", "AAPL", "MSFT"}
VERDICTS = tuple(load_llm().verdict_phrases)


def resolver(t: str) -> bool:
    return t in KNOWN


def rules(surface: LlmSurface = LlmSurface.RESEARCH) -> GroundingRules:
    return GroundingRules(surface, VERDICTS, resolver)


def reasons(
    note: str, surface: LlmSurface = LlmSurface.RESEARCH, conviction: float = 0.4
) -> list[str]:
    return check(Note(note=note, conviction=conviction), source_text(INPUTS, None), rules(surface))


# --- the rules -------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "note",
    [
        "Revenue over the last twelve months was $1.24B and ROIC was 15.2%.",
        "Net debt is $3.40B, as of the filing on 2026-02-01.",  # sign dropped: same figure
        "Its 10-K for FY2025 (Item 1A) lists risks; Q3 was the 3rd quarter.",  # labels
        "Example Corp (EXMP) files with the SEC; ROIC is a GAAP-adjacent measure.",
        "Revenue was $1.24 billion.",
        "My conviction is 0.4, which is my choice.",  # the answer's own number field
        "Peers include AAPL and MSFT.",  # resolves through the index
        "The fair value of derivatives and the buyback were disclosed by sell-side analysts.",
    ],
)
def test_grounded_prose_passes(note: str) -> None:
    assert reasons(note) == []


@pytest.mark.parametrize(
    ("note", "expected"),
    [
        ("Revenue was $1.31B.", "invented number 1.31 in note"),
        ("Revenue was $1.2B.", "invented number 1.2 in note"),  # rounding is inventing
        ("ROIC rose to 17%.", "invented number 17 in note"),
        ("Margins were 9.5% in 2027.", "invented number 9.5"),
        ("Filed on 2026-03-01.", "invented date 2026-03-01"),
        ("Unlike ZZQX, it has no debt.", "unknown ticker ZZQX in note"),
        ("It trades like BRK.Z does.", "unknown ticker BRK.Z"),
        ("The stock looks undervalued.", 'verdict phrase "undervalued" in note'),
        ("At this price it is Under-Valued.", 'verdict phrase "under valued"'),
        ("We set a price target above today's price.", 'verdict phrase "price target"'),
    ],
)
def test_ungrounded_prose_is_rejected(note: str, expected: str) -> None:
    found = reasons(note)
    assert any(expected in r for r in found), found


def test_verdicts_are_allowed_on_the_fund_surface() -> None:
    assert reasons("The stock looks undervalued.", LlmSurface.FUND) == []


def test_without_an_index_an_unseen_ticker_is_rejected() -> None:
    no_index = GroundingRules(LlmSurface.FUND, (), None)
    answer = Note(note="Compared with AAPL.", conviction=0.4)
    assert check(answer, source_text(INPUTS, None), no_index) == [
        "unknown ticker AAPL in note: not in the inputs or the index"
    ]


def test_ticker_fields_are_always_checked() -> None:
    class Pick(BaseModel):
        ticker: str
        peer_tickers: list[str]
        thesis: str

    ok = Pick(ticker="EXMP", peer_tickers=["AAPL"], thesis="EXMP has ROIC of 15.2%.")
    bad = Pick(ticker="ZZQX", peer_tickers=["MSFT", "QQQZ"], thesis="See above.")
    src = source_text(INPUTS, None)
    assert check(ok, src, rules(LlmSurface.FUND)) == []
    assert check(bad, src, rules(LlmSurface.FUND)) == [
        "unknown ticker ZZQX in ticker: not in the inputs or the index",
        "unknown ticker QQQZ in peer_tickers[1]: not in the inputs or the index",
    ]


def test_figures_skip_labels_and_keep_figures() -> None:
    text = "In Q3 FY2025 the 10-K said 1,204 staff, $1.24B, 14.2x, +2.3 pp and −3.1% on 2026-02-01."
    assert figures(text) == ["2026-02-01", "1,204", "1.24", "14.2", "2.3", "3.1"]


# --- through the gateway: rejected, retried once, then the plain view ------------------------


def ask(gateway: Gateway, surface: LlmSurface = LlmSurface.RESEARCH) -> Completion[Note]:
    return gateway.complete(
        purpose=PURPOSE,
        prompt=PROMPT,
        inputs=INPUTS,
        schema=Note,
        model_role=ModelRole.REASONING,
        surface=surface,
        tickers=resolver,
    )


def answer(note: str) -> str:
    return json.dumps({"note": note, "conviction": 0.4})


@pytest.mark.parametrize(
    ("planted", "reason"),
    [
        ("Revenue was $1.31B.", "invented number 1.31"),
        ("It is cheaper than ZZQX.", "unknown ticker ZZQX"),
        ("The stock is undervalued.", 'verdict phrase "undervalued"'),
    ],
    ids=["invented-number", "invented-ticker", "verdict"],
)
def test_planted_failures_retry_once_then_plain_view(
    gateway: Gateway, plant: Planter, planted: str, reason: str
) -> None:
    bad = answer(planted)
    plant(bad, inputs=INPUTS)
    first = check(Note.model_validate_json(bad), source_text(INPUTS, None), rules())
    plant(bad, inputs=INPUTS, retry_of=(bad, "\n".join(f"- {r}" for r in first)))

    result = ask(gateway)

    assert result.answer is None
    assert result.plain_reason is PlainReason.GROUNDING_FAILED
    g = result.grounding
    assert g is not None and g.attempts == 2 and g.fallback and not g.passed
    assert len(g.reasons) == 2 and all(reason in r for r in g.reasons)


def test_a_corrected_retry_is_grounded(gateway: Gateway, plant: Planter) -> None:
    bad = answer("Revenue was $1.31B.")
    plant(bad, inputs=INPUTS)
    why = "- invented number 1.31 in note: not in the inputs or the answer's number fields"
    plant(answer("Revenue was $1.24B."), inputs=INPUTS, retry_of=(bad, why))
    result = ask(gateway)
    assert result.ok and result.grounding is not None and result.grounding.attempts == 2


def test_tool_surface_refuses_raw_numbers(gateway: Gateway) -> None:
    with pytest.raises(ValueError, match="no company numbers"):
        gateway.complete(
            purpose=PURPOSE,
            prompt=PROMPT,
            inputs={"request": "ROIC above 15%", "limit": 50},
            schema=Note,
            model_role=ModelRole.REASONING,
            surface=LlmSurface.TOOL,
        )
