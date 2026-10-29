// The only place numbers become strings (SPEC §3.3). Values arrive in storage units
// (fractions for frac/pp); this module only renders them. Step 3 adds exhaustive tests.

import type { components } from "./api/types";

export type Unit = components["schemas"]["Unit"];

const MINUS = "−";

const countFmt = new Intl.NumberFormat("en-US", { maximumFractionDigits: 0 });
const fixed = (digits: number) =>
  new Intl.NumberFormat("en-US", { minimumFractionDigits: digits, maximumFractionDigits: digits, useGrouping: true });
const fixed0 = fixed(0);
const fixed1 = fixed(1);
const fixed2 = fixed(2);

/** "-1.2" → "−1.2": typographic minus everywhere. */
function signed(s: string): string {
  return s.startsWith("-") ? MINUS + s.slice(1) : s;
}

/** Avoid "−0.0%" when a tiny negative rounds to zero. */
function noNegZero(s: string): string {
  return /^-0(\.0+)?$/.test(s) ? s.slice(1) : s;
}

/** Company counts in the sieve, histograms and badges: 6,000. */
export function formatCount(n: number): string {
  return countFmt.format(n);
}

const USD_SCALES: [number, string][] = [
  [1e12, "T"],
  [1e9, "B"],
  [1e6, "M"],
  [1e3, "K"],
];

/** $1.24B / $312M / $9.38: three significant digits above $1,000. */
export function formatUsd(v: number): string {
  const abs = Math.abs(v);
  const sign = v < 0 ? MINUS : "";
  for (const [scale, suffix] of USD_SCALES) {
    // Round first so 999.96M becomes $1.00B rather than $1000M.
    if (abs >= scale * 0.9995) {
      const scaled = abs / scale;
      const digits = scaled >= 99.95 ? 0 : scaled >= 9.995 ? 1 : 2;
      return `${sign}$${fixed(digits).format(scaled)}${suffix}`;
    }
  }
  return `${sign}$${fixed2.format(abs)}`;
}

/** 0.152 → "15.2%". */
export function formatFrac(v: number): string {
  return signed(noNegZero(fixed1.format(v * 100))) + "%";
}

/** 0.023 → "+2.3 pp" (always signed). */
export function formatPp(v: number): string {
  const s = noNegZero(fixed1.format(v * 100));
  return (s.startsWith("-") ? MINUS + s.slice(1) : s === "0.0" ? s : "+" + s) + " pp";
}

/** 14.2 → "14.2x". */
export function formatMultiple(v: number): string {
  return signed(noNegZero(fixed1.format(v))) + "x";
}

/** 47 → "47 d". */
export function formatDays(v: number): string {
  return signed(noNegZero(fixed0.format(v))) + " d";
}

/** Integer scores with a known maximum render as "7/9"; anything else to 2 dp. */
export function formatScore(v: number, max?: number): string {
  if (max !== undefined && Number.isInteger(v)) return `${v}/${max}`;
  return signed(noNegZero(fixed2.format(v)));
}

export function formatBool(v: boolean): string {
  return v ? "Yes" : "No";
}

/**
 * Format any non-null metric value by unit. Null handling ("—" / "n/m") belongs to NullValue,
 * because it needs the reason code.
 */
export function formatValue(unit: Unit, v: number | boolean | string, opts: { scoreMax?: number } = {}): string {
  if (typeof v === "boolean") return formatBool(v);
  if (typeof v === "string") return v;
  if (!Number.isFinite(v)) return "n/m";
  switch (unit) {
    case "usd":
      return formatUsd(v);
    case "frac":
      return formatFrac(v);
    case "pp":
      return formatPp(v);
    case "x":
      return formatMultiple(v);
    case "days":
      return formatDays(v);
    case "score":
      return formatScore(v, opts.scoreMax);
    case "bool":
      return formatBool(v !== 0);
    case "text":
      return String(v);
  }
}
