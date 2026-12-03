"""Seams for a later trading algorithm (PLAN.md §9.1). Defined in WT-18, implemented later.

- `Clock`: nothing reads "today" directly, so the same code runs live or in replay (WT-26).
- `Broker`: the paper broker, an Alpaca paper adapter and any live broker share one shape; the
  fund never knows which it uses (WT-26). Anything but the paper broker needs PLAN.md §9.4.
- `Signal`: anything that scores tickers on a date (a preset's rank, a stress read, an agent's
  conviction) has one shape (WT-14 and later).
"""

from collections.abc import Mapping, Sequence
from datetime import date, datetime
from typing import Protocol, runtime_checkable

from glint.contracts.fund import Fill, OrderAck, OrderRequest, Position


@runtime_checkable
class Clock(Protocol):
    def now(self) -> datetime:
        """The current instant (UTC)."""
        ...

    def session(self) -> date:
        """The latest trading session whose close is known."""
        ...


@runtime_checkable
class Broker(Protocol):
    name: str

    def submit(self, order: OrderRequest) -> OrderAck: ...

    def positions(self, fund_id: str) -> list[Position]: ...

    def fills(self, fund_id: str, since: date | None = None) -> list[Fill]: ...


@runtime_checkable
class Signal(Protocol):
    name: str
    version: str

    def score(self, as_of: date, universe: Sequence[str]) -> Mapping[str, float | None]:
        """CIK -> score on `as_of`, using only what was public by then; None: no score."""
        ...
