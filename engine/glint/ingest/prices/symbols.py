"""Provider symbol ↔ Glint canonical symbol.

Canonical form (shared with WT-01): upper case, share class after a dot — `BRK.B`, `GOOGL`.

| Source  | Class B of Berkshire | Rule                                              |
|---------|----------------------|---------------------------------------------------|
| Massive | `BRK.B`              | already canonical for common classes; kept as-is  |
| Yahoo   | `BRK-B`              | dash ↔ dot                                        |
| SEC     | `BRK-B`              | dash → dot (`company_tickers_exchange.json`)      |

Massive marks preferreds and when-issued lines with lower-case letters (`BACpB`); those are left
untouched so they can never collide with a common-stock ticker, and they show up in the
unmatched report rather than being guessed at.
"""


def canonical_from_massive(symbol: str) -> str:
    return symbol.strip()


def to_massive(canonical: str) -> str:
    return canonical


def canonical_from_yahoo(symbol: str) -> str:
    return symbol.strip().upper().replace("-", ".")


def to_yahoo(canonical: str) -> str:
    return canonical.replace(".", "-")


def canonical_from_sec(symbol: str) -> str:
    return symbol.strip().upper().replace("-", ".")
