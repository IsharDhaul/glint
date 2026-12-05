"""Inputs built in code (WT-33 step 3): correlation, the book, the claims list."""

from contextlib import closing
from datetime import date, timedelta

import pytest

from glint.agents import inputs as ins
from glint.contracts.enums import Sector
from glint.fund import store as funds
from glint.fund.prices import Split
from glint.research.store import get_digest
from tests.agents.conftest import Setup
from tests.fund.helpers import price_book

DAYS = [date(2026, 1, 1) + timedelta(days=i) for i in range(30)]


def test_correlation_is_split_adjusted_and_exact() -> None:
    a = [100.0 * (1 + 0.01 * ((i * 7) % 5 - 2)) for i in range(30)]
    b = [2 * x for x in a]  # perfectly correlated with a
    b_split = [x if i < 15 else x / 2 for i, x in enumerate(b)]  # 2-for-1 on day 15
    pb = price_book(
        DAYS,
        {"SPY": [1.0] * 30, "AAA": a, "BBB": b_split},
        splits={"BBB": [Split(DAYS[15], 1.0, 2.0)]},
        sectors={"AAA": Sector.TECHNOLOGY, "BBB": Sector.TECHNOLOGY},
    )
    [c] = ins.correlations(pb, "AAA", ["BBB"], DAYS[-1], 20)
    assert c.value == pytest.approx(1.0)


def test_correlation_needs_the_whole_window() -> None:
    pb = price_book(DAYS, {"SPY": [1.0] * 30, "AAA": [1.0 + i for i in range(30)],
                           "BBB": [1.0 + i for i in range(10)]})  # fmt: skip
    [c] = ins.correlations(pb, "AAA", ["BBB"], DAYS[-1], 20)
    assert c.value is None and c.reason is not None and "20" in c.reason
    short = ins.correlations(pb, "AAA", ["BBB"], DAYS[-1], 120)
    assert short[0].value is None and "fewer than 120" in (short[0].reason or "")
    view = ins.correlation_view(short, 120)
    assert view["with_holdings"][0]["correlation"] == "—"


def test_a_flat_series_has_no_correlation() -> None:
    pb = price_book(
        DAYS, {"SPY": [1.0] * 30, "AAA": [5.0] * 30, "BBB": [1.0 + i for i in range(30)]}
    )
    [c] = ins.correlations(pb, "AAA", ["BBB"], DAYS[-1], 20)
    assert c.value is None and c.reason == "a series with no variation"


def test_the_book_and_claims_are_formatted_as_the_page_shows_them(setup: Setup) -> None:
    s = setup
    with closing(s.room.connect()) as con:
        f = funds.get(con, s.room.owner_id, s.fund_id)
        state = ins.fund_state(
            con, s.room.owner_id, f, s.room.prices, session=s.clock.session(), ticker=s.ticker
        )
        digest = get_digest(con, s.room.owner_id, s.report_id)
    assert digest is not None
    view = ins.book_view(state, s.room.prices)
    assert view["nav"] == "$1.00M" and view["cash_weight"] == "100.0%"
    assert view["holdings"] == []
    claims = ins.claims_view(digest)
    assert claims and all(":" in v for v in claims.values())
    assert set(claims) <= {f.key for f in digest.figures()}
    ctx = ins.digest_context(digest)
    assert set(ctx) == {"digest", "claims"}
