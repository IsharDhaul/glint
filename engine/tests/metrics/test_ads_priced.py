"""WT-56: ADS-priced companies' market cap (config/share_classes.yaml `ads_priced`).

ONC (BeOne Medicines, 10-Q 0001628280-26-070477): 1,484,939,031 ordinary shares on the cover, an ADS
closing at $438.91 that represents 13 of them. Price x count was $652 billion; the company is $50 billion.
"""

import re
from datetime import date

import polars as pl
import pytest
from pydantic import ValidationError

from glint.metrics.share_classes import ShareClass, ShareClassEntry, load_share_classes
from glint.universe.listed_classes import AdsPriced, load_ads_priced
from tests.metrics.frames import cell, run

D = date
COVER = D(2026, 10, 1)  # before the frames' price date, 2026-10-28
ONC = "0001651308"
SHARES, CLOSE = 1_484_939_031.0, 438.91


def co(cik: str, ticker: str) -> dict[str, object]:
    return {"cik": cik, "tickers": [ticker], "primary_ticker": ticker}


def rows(cik: str) -> list[tuple[object, ...]]:
    return [
        (cik, "revenue", "ttm", D(2026, 9, 30), 400),
        (cik, "equity", "mrq", D(2026, 9, 30), 200),
        (cik, "shares_outstanding", "mrq", COVER, SHARES, False, None, D(2026, 10, 5), None,
         "EntityCommonStockSharesOutstanding"),
    ]  # fmt: skip


@pytest.fixture(scope="module")
def out() -> pl.DataFrame:
    fin = [*rows(ONC), *rows("0000000042")]
    companies = [co(ONC, "ONC"), co("0000000042", "ORD")]
    prices = [{"ticker": "ONC", "close": CLOSE}, {"ticker": "ORD", "close": CLOSE}]
    return run(fin, companies, prices)


def test_an_ads_priced_company_divides_the_ordinary_count_by_the_ratio(out: pl.DataFrame) -> None:
    value, code, msg = cell(out, ONC, "market_cap")
    assert value == pytest.approx(SHARES / 13 * CLOSE)
    assert 50e9 < value < 51e9
    assert code == "DERIVED_INPUT"  # the note says what was done
    assert msg is not None and "÷ 13" in msg and "0001628280-26-070477" in msg


def test_everyone_else_keeps_count_times_price(out: pl.DataFrame) -> None:
    value, code, _ = cell(out, "0000000042", "market_cap")
    assert value == pytest.approx(SHARES * CLOSE)
    assert code is None


def test_enterprise_value_follows_the_corrected_cap(out: pl.DataFrame) -> None:
    ev, _, _ = cell(out, ONC, "enterprise_value")
    cap, _, _ = cell(out, ONC, "market_cap")
    assert ev is None or abs(ev - cap) < cap  # built on the cap, not on the 13x figure


def test_a_split_after_the_count_is_still_applied_and_both_are_said() -> None:
    splits = pl.DataFrame(
        {
            "ticker": ["ONC"],
            "execution_date": [D(2026, 10, 10)],
            "split_from": [1.0],
            "split_to": [2.0],
        }
    )
    out = run(rows(ONC), [co(ONC, "ONC")], [{"ticker": "ONC", "close": CLOSE}], splits=splits)
    value, _, msg = cell(out, ONC, "market_cap")
    assert value == pytest.approx(SHARES * 2 / 13 * CLOSE)
    assert msg is not None and "÷ 13" in msg and "split" in msg


# --- the config ----------------------------------------------------------------------------

WORDS = {"three": 3, "five": 5, "twenty": 20, "thirty-five": 35}


def stated_ratio(quote: str) -> int:
    q = " ".join(quote.split()).lower()
    digits = re.search(r"representing (?:thirty-five \()?([\d,]+)\)? (?:class a )?ordinary", q)
    if digits:
        return int(digits.group(1).replace(",", ""))
    word = re.search(
        r"representing (thirty-five|twenty|three|five)(?: \(35\))? (?:class a )?ordinary", q
    )
    assert word, q
    return WORDS[word.group(1)]


def test_every_entry_states_its_ratio_in_the_covers_own_words() -> None:
    entries = load_ads_priced()
    assert {e.ticker for e in entries.values()} == {
        "ONC",
        "AKTX",
        "ZLAB",
        "SLN",
        "DBVT",
        "GPCR",
        "AMBO",
        "QNRX",
    }
    for e in entries.values():
        assert stated_ratio(e.quote) == e.ordinary_per_ads, e.ticker
        assert e.checked_by


def test_the_cross_checks_add_up() -> None:
    """ONC: 766,039,443 ordinary shares held as 58,926,111 ADSs of 13; QNRX: 4,804,162 ADSs of 35."""
    entries = {e.ticker: e for e in load_ads_priced().values()}
    onc = entries["ONC"].cross_check or ""
    assert "766,039,443" in onc and 766_039_443 / 13 == 58_926_111
    qnrx = entries["QNRX"].cross_check or ""
    assert "4,804,162" in qnrx and abs(4_804_162 * 35 - 168_145_655) < 100


def test_companies_whose_price_is_per_ordinary_share_have_no_entry() -> None:
    tickers = {e.ticker for e in load_ads_priced().values()}
    assert not tickers & {
        "IMCR",
        "AUTL",
        "BCYC",
        "NNDM",
        "CRTO",
    }  # one ADS = one ordinary share, or no ADS


def test_the_whole_share_classes_file_loads_with_the_ads_section() -> None:
    """`load_share_classes` validates every top-level key of the file and the stage calls it, so a key
    it doesn't know stops `glint refresh` (found by running `glint audit` on the real build)."""
    load_share_classes()  # raises on a key the model doesn't declare


def test_an_ads_company_on_the_share_class_path_fails_loudly() -> None:
    """The class sum prices ordinary shares at the ADS close; it must never do that silently."""

    def cls(ticker: str) -> ShareClass:
        return ShareClass(
            ticker=ticker,
            shares_outstanding=1e6,
            as_of=COVER,
            accn="0000000000-26-000001",
            reason="x",
        )

    entry = ShareClassEntry(
        cik=ONC, name="BeOne", source="s", keyed_by="k", classes=[cls("ONC"), cls("ONCB")]
    )
    prices = [{"ticker": "ONC", "close": CLOSE}, {"ticker": "ONCB", "close": CLOSE}]
    with pytest.raises(ValueError, match="ads_priced and share classes both apply"):
        run(rows(ONC), [co(ONC, "ONC")], prices, share_classes={ONC: entry})


def test_a_stale_ordinary_share_count_is_still_stale_for_an_ads_company() -> None:
    old = D(2024, 1, 5)  # more than a year before the balance sheet
    fin = [
        (ONC, "revenue", "ttm", D(2026, 9, 30), 400),
        (ONC, "equity", "mrq", D(2026, 9, 30), 200),
        (ONC, "shares_outstanding", "mrq", old, SHARES, False, None, D(2024, 2, 1), None,
         "EntityCommonStockSharesOutstanding"),
    ]  # fmt: skip
    value, code, _ = cell(
        run(fin, [co(ONC, "ONC")], [{"ticker": "ONC", "close": CLOSE}]), ONC, "market_cap"
    )
    assert value is None and code == "STALE_DATA"


def test_the_ads_entry_is_validated() -> None:
    good = {
        "cik": "0001651308", "ticker": "ONC", "ordinary_per_ads": 13, "source": "10-Q cover",
        "accn": "0001628280-26-070477", "checked_by": "x",
        "quote": "American Depositary Shares, each representing 13 Ordinary Shares",
    }  # fmt: skip
    assert AdsPriced.model_validate(good).ordinary_per_ads == 13
    assert AdsPriced.model_validate(
        {**good, "quote": "each ADS representing thirty-five (35) ordinary shares"}
    )
    for bad in (
        {"ordinary_per_ads": 1},  # one ADS = one ordinary share needs no entry
        {"quote": "he heads the ordinary shares of the company"},  # "ads" inside a word
        {"accn": "70477"},
        {"cik": "1651308"},
    ):
        with pytest.raises(ValidationError):
            AdsPriced.model_validate({**good, **bad})
