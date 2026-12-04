"""Figures written once: numbers and dates formatted exactly as `web/src/lib/format.ts` does them.

The figures a model reads must match the page character for character, or grounding would reject
a correct "15.2%" because the page said "15.2%" and the prompt said "0.152". Every function here
mirrors one in `format.ts`, same name in snake_case, same rules. A parity test runs both over a
shared table (`engine/tests/fixtures/llm/format_parity.json`); change one side and it fails.

Rounding follows V8's `Intl.NumberFormat`: the shortest decimal that round-trips the double (what
`String(v)` prints, and what Python's `repr` prints), rounded half away from zero ("halfExpand").
So 1.005 gives "1.01" on both sides, although the double is really 1.00499…; rounding the exact
binary value (`Decimal(1.005)`) would give "1.00" and break parity.

One known gap: an ISO timestamp with no offset is local time to a browser but UTC here. Glint's
API always sends offsets, and the parity table doesn't include such a value.
"""

import math
import re
from datetime import UTC, date, datetime
from decimal import ROUND_HALF_UP, Decimal
from zoneinfo import ZoneInfo

from glint.contracts.enums import Unit

MINUS = "−"
DASH = "—"
NOT_MEANINGFUL = "n/m"


def _fixed(v: float, digits: int) -> str:
    """`Intl.NumberFormat("en-US", {min/maxFractionDigits: digits, useGrouping: true})`."""
    if math.isnan(v):
        return "NaN"
    if math.isinf(v):
        return "∞" if v > 0 else "-∞"
    q = Decimal(repr(float(v))).quantize(Decimal(1).scaleb(-digits), rounding=ROUND_HALF_UP)
    return f"{q:,f}"


def _signed(s: str) -> str:
    return MINUS + s[1:] if s.startswith("-") else s


_NEG_ZERO = re.compile(r"^-0(\.0+)?$")


def _no_neg_zero(s: str) -> str:
    return s[1:] if _NEG_ZERO.match(s) else s


def _js_round(x: float) -> float:
    """`Math.round`: halves go up (towards +∞), so −2.5 → −2; NaN and ±∞ pass through."""
    return float(math.floor(x + 0.5)) if math.isfinite(x) else x


def format_count(n: float) -> str:
    return _fixed(n, 0)


_USD_SCALES = ((1e12, "T"), (1e9, "B"), (1e6, "M"), (1e3, "K"))


def format_usd(v: float) -> str:
    """$1.24B / $312M / $9.38: three significant digits above $1,000."""
    a = abs(v)
    sign = MINUS if v < 0 else ""
    for scale, suffix in _USD_SCALES:
        if a >= scale * 0.9995:
            scaled = a / scale
            digits = 0 if scaled >= 99.95 else 1 if scaled >= 9.995 else 2
            return f"{sign}${_fixed(scaled, digits)}{suffix}"
    return f"{sign}${_fixed(a, 2)}"


_SHORT_ZEROS = re.compile(r"\.0+(?=[KMB]$)")
_SHORT_TRAILING = re.compile(r"(\.\d*?)0+(?=[KMB]$)")


def format_usd_short(v: float) -> str:
    """A dollar amount in a sentence, trailing zeros dropped: $1M, $2B, $1.5B, $312M."""
    s = _SHORT_ZEROS.sub("", format_usd(v), count=1)
    return _SHORT_TRAILING.sub(r"\1", s, count=1)


def format_frac(v: float) -> str:
    """0.152 → "15.2%"."""
    return _signed(_no_neg_zero(_fixed(v * 100, 1))) + "%"


def format_pp(v: float) -> str:
    """0.023 → "+2.3 pp" (always signed)."""
    s = _no_neg_zero(_fixed(v * 100, 1))
    if s.startswith("-"):
        out = MINUS + s[1:]
    elif s == "0.0":
        out = s
    else:
        out = "+" + s
    return out + " pp"


def format_multiple(v: float) -> str:
    """14.2 → "14.2x"."""
    return _signed(_no_neg_zero(_fixed(v, 1))) + "x"


def format_days(v: float) -> str:
    """47 → "47 d"."""
    return _signed(_no_neg_zero(_fixed(v, 0))) + " d"


def format_score(v: float, score_max: int | None = None) -> str:
    """Integer scores with a known maximum render as "7/9"; anything else to 2 dp."""
    if score_max is not None and float(v).is_integer():
        return f"{int(v)}/{score_max}"
    return _signed(_no_neg_zero(_fixed(v, 2)))


def format_bool(v: bool) -> str:
    return "Yes" if v else "No"


# Display metadata mirrored from format.ts (SCORE_MAX, COUNT_METRICS); not thresholds.
SCORE_MAX: dict[str, int] = {"piotroski_f": 9}
COUNT_METRICS = frozenset({"flag_count"})


def format_gap(unit: Unit, gap: float) -> str:
    """A gap in the metric's own unit, without a sign: "7.5 pp", "0.4x", "$120M", "12 d"."""
    g = abs(gap)
    if unit in (Unit.FRAC, Unit.PP):
        return "< 0.1 pp" if g > 0 and g * 100 < 0.05 else f"{_fixed(g * 100, 1)} pp"
    if unit is Unit.X and 0 < g < 0.05:
        return "< 0.1x"
    return format_value(unit, g)


def format_percentile_points(gap: float) -> str:
    """0.03 → "3.0 pts"."""
    return f"{_fixed(abs(gap) * 100, 1)} pts"


def format_price(v: float) -> str:
    """A share price, always two decimals: "$512.40"."""
    return f"{MINUS if v < 0 else ''}${_fixed(abs(v), 2)}"


def _clamp01(p: float) -> float:
    """`Math.min(1, Math.max(0, p))`: NaN stays NaN (Python's min/max would drop it)."""
    return p if math.isnan(p) else min(1.0, max(0.0, p))


def format_percentile(p: float) -> str:
    """0.873 → "p87"."""
    return f"p{format_count(_js_round(_clamp01(p) * 100))}"


def describe_percentile(p: float, better: str, scope: str) -> str:
    """Higher-is-better p87 → "better than 87% of Technology"; neutral → "higher than 87% of …"."""
    pct = _js_round(_clamp01(p) * 100)
    if better == "neutral":
        return f"higher than {format_count(pct)}% of {scope}"
    return f"better than {format_count(pct if better == 'higher' else 100 - pct)}% of {scope}"


def format_metric(metric_id: str, unit: Unit, v: float | bool | str) -> str:
    """A metric's non-null value, using its id for score scales and plain counts."""
    if (
        metric_id in COUNT_METRICS
        and isinstance(v, int | float)
        and not isinstance(v, bool)
        and float(v).is_integer()
    ):
        return format_count(v)
    return format_value(unit, v, score_max=SCORE_MAX.get(metric_id))


def format_value(unit: Unit, v: float | bool | str, *, score_max: int | None = None) -> str:
    """Any non-null value by unit. Nulls ("—" / "n/m") need a reason code, so callers do those."""
    if isinstance(v, bool):
        return format_bool(v)
    if isinstance(v, str):
        return v
    if not math.isfinite(v):
        return NOT_MEANINGFUL
    match unit:
        case Unit.USD:
            return format_usd(v)
        case Unit.FRAC:
            return format_frac(v)
        case Unit.PP:
            return format_pp(v)
        case Unit.X:
            return format_multiple(v)
        case Unit.DAYS:
            return format_days(v)
        case Unit.SCORE:
            return format_score(v, score_max)
        case Unit.BOOL:
            return format_bool(v != 0)
        case Unit.TEXT:
            return _js_string(v)


def _js_string(v: float) -> str:
    """`String(v)`: JavaScript's Number-to-String, from the same shortest round-trip digits.

    Plain digits while the decimal exponent n is in (−6, 21]; exponent form ("1e+21", "1e-7")
    outside it. Python's `repr` switches at different points ("1e-05", "1e+16").
    """
    if math.isnan(v):
        return "NaN"
    if math.isinf(v):
        return "Infinity" if v > 0 else "-Infinity"
    if v == 0:
        return "0"
    sign = "-" if v < 0 else ""
    t = Decimal(repr(abs(float(v)))).normalize().as_tuple()
    digits = "".join(map(str, t.digits))
    k = len(digits)
    n = int(t.exponent) + k
    if k <= n <= 21:
        s = digits + "0" * (n - k)
    elif 0 < n <= 21:
        s = f"{digits[:n]}.{digits[n:]}"
    elif -6 < n <= 0:
        s = f"0.{'0' * -n}{digits}"
    else:
        e = n - 1
        mantissa = digits[0] + (f".{digits[1:]}" if k > 1 else "")
        s = f"{mantissa}e{'+' if e >= 0 else '-'}{abs(e)}"
    return sign + s


_BARE_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_ET = ZoneInfo("America/New_York")


def _parse_date(iso: str) -> datetime | None:
    try:
        if _BARE_DATE.match(iso):
            return datetime.combine(date.fromisoformat(iso), datetime.min.time(), UTC)
        d = datetime.fromisoformat(iso)
    except ValueError:
        return None
    return d if d.tzinfo is not None else d.replace(tzinfo=UTC)


def format_date(iso: str | None) -> str:
    """Any ISO date or timestamp → its UTC calendar date, "2026-01-01"; "—" if missing."""
    d = _parse_date(iso) if iso else None
    return d.astimezone(UTC).strftime("%Y-%m-%d") if d else DASH


_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
_MMDD = re.compile(r"^(\d{2})(\d{2})$")


def format_fiscal_year_end(mmdd: str | None) -> str:
    """SEC fiscal year end "1231" → "Dec 31"; anything else as given."""
    m = _MMDD.match(mmdd) if mmdd else None
    month = int(m.group(1)) if m else 0
    if m is None or not 1 <= month <= 12:
        return mmdd if mmdd is not None else DASH
    return f"{_MONTHS[month - 1]} {int(m.group(2))}"


def format_datetime_et(iso: str | None) -> str:
    """An ISO timestamp → "2026-01-02 03:00 ET" (the freshness line)."""
    d = _parse_date(iso) if iso else None
    return d.astimezone(_ET).strftime("%Y-%m-%d %H:%M ET") if d else DASH
