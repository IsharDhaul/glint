"""The fund's invariants (WT-26), as pure checks. Written before the code they check.

On every session the fund has processed:

1. **NAV identity.** The stored NAV equals cash plus the sum of quantity × close, where cash and
   quantities are re-derived from the ledger's fills and split adjustments, and each close is
   read straight from the build (the session's close, or the last close before it for a name
   that stopped trading). The stored cash and positions value match the same derivation.
2. **Fills only at session closes.** Every fill's session is a trading session, the name has a
   close that session, and the fill price is that close times (1 ± slippage): + for a buy,
   − for a sell, with the slippage the fill row records.
3. **Cash never negative**, and (fund v1, D5) no position below zero shares.
4. **The hash chain verifies** (`glint.fund.ledger.verify`).

Each check returns the violations it found; an empty list means it holds. `glint.fund.audit`
loads a fund's rows and runs every check on every session; the tests run it after every replay.
"""

from collections.abc import Collection, Mapping
from dataclasses import dataclass
from datetime import date

from glint.contracts.enums import OrderSide
from glint.fund.ledger import ChainCheck

MONEY_TOLERANCE = 1e-6
"""Dollars. Float sums over a $1,000,000 book carry error near 1e-10; anything above a
millionth of a cent is a real disagreement, not rounding."""

PRICE_RELATIVE_TOLERANCE = 1e-12
"""A fill price is close × (1 ± slippage) computed in floats: equal to about 1e-16 relative."""


@dataclass(frozen=True)
class Violation:
    invariant: str
    session: date | None
    detail: str

    def __str__(self) -> str:
        when = self.session.isoformat() if self.session else "-"
        return f"{self.invariant} @ {when}: {self.detail}"


@dataclass(frozen=True)
class SessionFacts:
    """One processed session: what was stored, and what re-deriving it from scratch gives."""

    session: date
    stored_cash: float
    stored_positions_value: float
    stored_nav: float
    cash: float  # re-derived from fills and split adjustments
    holdings: Mapping[str, float]  # ticker -> shares, re-derived
    closes: Mapping[str, float | None]  # ticker -> the close it is marked at, from the build


@dataclass(frozen=True)
class FillFacts:
    fill_id: str
    ticker: str
    side: OrderSide
    price: float
    slippage_bps: float
    session: date


def _money_equal(a: float, b: float) -> bool:
    return abs(a - b) <= MONEY_TOLERANCE


def nav_identity(s: SessionFacts) -> list[Violation]:
    found: list[Violation] = []
    missing = sorted(t for t, q in s.holdings.items() if q != 0 and s.closes.get(t) is None)
    if missing:
        found.append(Violation("nav_identity", s.session, f"no close to mark {missing} at"))
        return found
    positions = sum(q * (s.closes[t] or 0.0) for t, q in s.holdings.items())
    expected = s.cash + positions
    if not _money_equal(s.stored_cash, s.cash):
        found.append(
            Violation(
                "nav_identity",
                s.session,
                f"stored cash {s.stored_cash!r} but fills give {s.cash!r}",
            )
        )
    if not _money_equal(s.stored_positions_value, positions):
        found.append(
            Violation(
                "nav_identity",
                s.session,
                f"stored positions value {s.stored_positions_value!r} but Σ quantity × close"
                f" is {positions!r}",
            )
        )
    if not _money_equal(s.stored_nav, expected):
        found.append(
            Violation(
                "nav_identity",
                s.session,
                f"stored NAV {s.stored_nav!r} but cash + Σ quantity × close is {expected!r}",
            )
        )
    return found


def cash_never_negative(s: SessionFacts) -> list[Violation]:
    found: list[Violation] = []
    if s.cash < 0 or s.stored_cash < 0:
        found.append(
            Violation("cash_never_negative", s.session, f"cash {min(s.cash, s.stored_cash)!r}")
        )
    shorts = sorted(t for t, q in s.holdings.items() if q < 0)
    if shorts:
        found.append(Violation("no_short_positions", s.session, f"below zero shares: {shorts}"))
    return found


def fill_at_close(f: FillFacts, close: float | None, sessions: Collection[date]) -> list[Violation]:
    """`close` is the build's close for the fill's ticker on the fill's session (None: no bar)."""
    if f.session not in sessions:
        return [Violation("fill_at_close", f.session, f"fill {f.fill_id}: not a trading session")]
    if close is None:
        return [Violation("fill_at_close", f.session, f"fill {f.fill_id}: {f.ticker} has no close")]
    s = f.slippage_bps / 10_000
    expected = close * (1 + s) if f.side is OrderSide.BUY else close * (1 - s)
    if abs(f.price - expected) > PRICE_RELATIVE_TOLERANCE * expected:
        return [
            Violation(
                "fill_at_close",
                f.session,
                f"fill {f.fill_id}: price {f.price!r}, but the close {close!r} with"
                f" {f.slippage_bps} bps slippage gives {expected!r}",
            )
        ]
    return []


def chain_verifies(check: ChainCheck) -> list[Violation]:
    if check.ok:
        return []
    return [Violation("hash_chain", None, f"seq {check.first_bad_seq}: {check.reason}")]
