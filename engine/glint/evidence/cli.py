"""`glint evidence TICKER --since DATE [--json]` (WT-65)."""

from glint.core.cli_stub import stub_app

app = stub_app(
    "WT-65", "Filings since a date as evidence: 8-K releases, risk-heading changes, guidance quotes"
)
