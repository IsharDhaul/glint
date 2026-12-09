"""Filings since a date from the real submissions index (WT-65 step 1)."""

import copy
from datetime import UTC, date, datetime

from glint.evidence.config import load_config
from glint.evidence.filings import filings_since, parse_accepted, previous_annual
from tests.evidence.conftest import submission

CFG = load_config()
AAPL = "0000320193"
ADBE = "0000796343"


def rows(cik: str, since: date) -> list[tuple[str, str, tuple[str, ...]]]:
    return [
        (f.form, f.accession, f.items) for f in filings_since(submission(cik), since, CFG).filings
    ]


def test_adbe_since_june_keeps_10q_and_8k_with_kept_items_only() -> None:
    """The index has 8-Ks for items 5.02 only (07-17, and the 8-K/A of 12-01), an S-8, Form 3s,
    4s, 144s and 13Gs since June: none are evidence."""
    assert rows(ADBE, date(2026, 6, 1)) == [
        ("8-K", "0000796343-26-000109", ("2.02", "5.02", "9.01")),
        ("10-Q", "0000796343-26-000112", ()),
        ("8-K", "0000796343-26-000144", ("5.02", "7.01", "9.01")),
        ("8-K", "0000796343-26-000147", ("2.02", "9.01")),
        ("10-Q", "0000796343-26-000156", ()),
    ]


def test_aapl_since_june_includes_the_agent_filed_8_01() -> None:
    assert rows(AAPL, date(2026, 6, 1)) == [
        ("8-K", "0000320193-26-000018", ("2.02", "9.01")),
        ("10-Q", "0000320193-26-000020", ()),
        ("8-K", "0000320193-26-000024", ("2.02", "9.01")),
        ("10-K", "0000320193-26-000026", ()),
        ("8-K", "0001140361-26-042798", ("8.01", "9.01")),
    ]


def test_since_is_the_new_york_acceptance_day() -> None:
    """AAPL's Q4 8-K: accepted 2026-11-02T21:30:23Z = 16:30 New York on 11-02."""
    assert "0000320193-26-000024" in [a for _, a, _ in rows(AAPL, date(2026, 11, 2))]
    assert "0000320193-26-000024" not in [a for _, a, _ in rows(AAPL, date(2026, 11, 3))]


def test_acceptance_times_are_utc() -> None:
    assert parse_accepted("2026-09-10T20:06:14.000Z") == datetime(
        2026, 9, 10, 20, 6, 14, tzinfo=UTC
    )
    assert parse_accepted("") is None and parse_accepted(None) is None


def test_completeness_follows_the_recent_block() -> None:
    """The trimmed index starts 2025-06-12 (ADBE) with older pages listed in `files`: a date on
    or before that start can't be shown complete."""
    sub = submission(ADBE)
    assert filings_since(sub, date(2026, 6, 1), CFG).complete
    old = filings_since(sub, date(2025, 1, 1), CFG)
    assert not old.complete and old.covered_from == date(2025, 6, 12)
    no_pages = copy.deepcopy(sub)
    no_pages["filings"]["files"] = []
    assert filings_since(no_pages, date(2025, 1, 1), CFG).complete


def test_amended_8k_counts_only_with_a_kept_item() -> None:
    sub = copy.deepcopy(submission(ADBE))
    rec = sub["filings"]["recent"]
    i = rec["accessionNumber"].index("0000796343-26-000175")  # 8-K/A, item 5.02
    assert rec["form"][i] == "8-K/A"
    assert "0000796343-26-000175" not in [a for _, a, _ in rows(ADBE, date(2026, 6, 1))]
    rec["items"][i] = "2.02"
    kept = [f.accession for f in filings_since(sub, date(2026, 6, 1), CFG).filings]
    assert "0000796343-26-000175" in kept


def test_previous_annual_is_the_10k_before() -> None:
    sub = submission(AAPL)
    latest = next(f for f in filings_since(sub, date(2026, 6, 1), CFG).filings if f.form == "10-K")
    prev = previous_annual(sub, latest, CFG)
    assert prev is not None and prev.accession == "0000320193-25-000079"
    assert previous_annual(sub, prev, CFG) is None  # the trimmed index holds no earlier one
