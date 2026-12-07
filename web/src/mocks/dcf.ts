// The DCF for mock mode (WT-53): a port of the engine's method (engine/glint/valuation/dcf.py
// and service.py), because mock mode has no server. It is never trusted on its own: dcf.test.ts
// requires it to reproduce every case the engine computed (web/mocks/valuation_dcf_cases.json),
// values, n/m reasons and refusal sentences included. Real mode never imports this file.
//
// The inputs, their sources and their notes come from the engine's own default answer for the
// company (web/mocks/valuation_dcf.json); only the arithmetic and the sentences that depend on
// the assumptions are done here.

import type { components } from "@/lib/api/types";

type S = components["schemas"];
type Note = S["CellNote"];
type Assumptions = S["DcfAssumptions"];
type Config = S["DcfConfigResponse"];
/** A full set of assumptions: the years are always filled. */
export type Choice = { growth: number; discount_rate: number; terminal_growth: number; years: number };

const SEARCH_LOW = -0.99;
const SEARCH_HIGH = 10;
const SEARCH_TOLERANCE = 1e-12;
const MAX_STEPS = 200;
const BLOCKING = new Set(["NOT_APPLICABLE_SECTOR", "FOREIGN_PRICE_BASIS"]);

export class AssumptionError extends Error {
  constructor(readonly problems: string[]) {
    super(problems.join("; "));
  }
}

// --- Words (Python's f"{x:g}" and {:,.1f}, by hand: only lib/format.ts may format numbers) ----

const round = (x: number, digits: number) => Math.round(x * 10 ** digits) / 10 ** digits;
const grouped = (s: string) => s.replace(/\B(?=(\d{3})+(?!\d))/g, ",");
/** 0.025 → "2.5%"; 0.5 → "50%". Up to six decimals of the percentage, no trailing zeros. */
const pct = (x: number) => `${String(round(x * 100, 6))}%`;
/** n to one decimal with the zero kept ("2.0"), thousands grouped. */
function oneDecimal(n: number): string {
  const r = round(n, 1);
  return grouped(Number.isInteger(r) ? `${String(r)}.0` : String(r));
}
/** The engine's `_usd`: $12.3B, $4.5M, $1,234, with a typographic minus. */
function usd(x: number): string {
  const sign = x < 0 ? "−" : "";
  const a = Math.abs(x);
  for (const [size, suffix] of [[1e12, "T"], [1e9, "B"], [1e6, "M"]] as const) {
    if (a >= size) return `${sign}$${oneDecimal(a / size)}${suffix}`;
  }
  return `${sign}$${grouped(String(Math.round(a)))}`;
}

// --- The method ------------------------------------------------------------------------------

export type Dcf = { pvExplicit: number; pvTerminal: number; enterpriseValue: number; equityValue: number; valuePerShare: number; terminalShare: number };

export function dcf(p: { fcf0: number; netDebt: number; shares: number; growth: number; discount: number; terminal: number; years: number }): Dcf {
  let pvExplicit = 0;
  for (let t = 1; t <= p.years; t++) pvExplicit += (p.fcf0 * (1 + p.growth) ** t) / (1 + p.discount) ** t;
  const fcfN = p.fcf0 * (1 + p.growth) ** p.years;
  const terminalValue = (fcfN * (1 + p.terminal)) / (p.discount - p.terminal);
  const pvTerminal = terminalValue / (1 + p.discount) ** p.years;
  const ev = pvExplicit + pvTerminal;
  const equity = ev - p.netDebt;
  return { pvExplicit, pvTerminal, enterpriseValue: ev, equityValue: equity, valuePerShare: equity / p.shares, terminalShare: pvTerminal / ev };
}

/** The growth today's price implies (bisection, as the engine), or null if none in the search limits. */
export function impliedGrowth(p: { price: number; fcf0: number; netDebt: number; shares: number; discount: number; terminal: number; years: number }): number | null {
  const gap = (g: number) => dcf({ ...p, growth: g }).valuePerShare - p.price;
  let lo = SEARCH_LOW;
  let hi = SEARCH_HIGH;
  if (gap(lo) > 0 || gap(hi) < 0) return null;
  for (let i = 0; i < MAX_STEPS; i++) {
    const mid = (lo + hi) / 2;
    const f = gap(mid);
    if (f === 0 || hi - lo < SEARCH_TOLERANCE) return mid;
    if (f < 0) lo = mid;
    else hi = mid;
  }
  return (lo + hi) / 2;
}

/** The configured defaults. */
export const defaultsOf = (cfg: Config): Choice => ({ growth: cfg.growth.default, discount_rate: cfg.discount_rate.default, terminal_growth: cfg.terminal_growth.default, years: cfg.years.default });

/** `a` with its years filled from config, after checking every value against its range. */
export function resolve(a: Assumptions, cfg: Config): Choice {
  const problems: string[] = [];
  const fields = [
    ["Growth", a.growth, cfg.growth],
    ["Discount rate", a.discount_rate, cfg.discount_rate],
    ["Terminal growth", a.terminal_growth, cfg.terminal_growth],
  ] as const;
  for (const [label, v] of fields) if (!Number.isFinite(v)) problems.push(`${label} must be a finite number`);
  if (problems.length > 0) throw new AssumptionError(problems);
  for (const [label, v, r] of fields) {
    if (v < r.min || v > r.max) problems.push(`${label} ${pct(v)} is outside the allowed range ${pct(r.min)} to ${pct(r.max)}`);
  }
  if (a.discount_rate - a.terminal_growth < cfg.min_discount_minus_terminal - 1e-12) {
    problems.push(`The discount rate (${pct(a.discount_rate)}) must exceed terminal growth (${pct(a.terminal_growth)}) by at least ${pct(cfg.min_discount_minus_terminal)}`);
  }
  const years = a.years ?? cfg.years.max;
  if (years < 1 || years > cfg.years.max) problems.push(`Explicit years must be between 1 and ${String(cfg.years.max)}`);
  if (problems.length > 0) throw new AssumptionError(problems);
  return { growth: a.growth, discount_rate: a.discount_rate, terminal_growth: a.terminal_growth, years };
}

const sameAssumptions = (a: Choice, b: Choice) => a.growth === b.growth && a.discount_rate === b.discount_rate && a.terminal_growth === b.terminal_growth && a.years === b.years;

/**
 * The result for `a`, from the engine's default answer for the company (`base`): its inputs are
 * the same whatever the assumptions are, and so is every reason that doesn't depend on them
 * (sector, price basis, a missing input, free cash flow that isn't positive).
 */
export function result(base: S["DcfResponse"], a: Choice): S["DcfResult"] {
  const input = (name: string) => base.inputs.find((i) => i.name === name);
  const fcf = input("fcf_ttm")?.value ?? null;
  const nd = input("net_debt")?.value ?? null;
  const shares = input("diluted_shares")?.value ?? null;
  const price = input("price")?.value ?? null;
  const baseCode = base.result.note?.code;
  const independent = (baseCode !== undefined && BLOCKING.has(baseCode)) || fcf === null || nd === null || shares === null || fcf <= 0 || shares <= 0;
  if (independent) return base.result;

  const kw = { fcf0: fcf, netDebt: nd, shares, discount: a.discount_rate, terminal: a.terminal_growth };
  const d = dcf({ ...kw, growth: a.growth, years: a.years });
  const implied = price !== null && price > 0 ? impliedGrowth({ ...kw, price, years: a.years }) : null;
  let note: Note | null = null;
  let value: number | null = d.valuePerShare;
  if (d.equityValue <= 0) {
    value = null;
    note = { code: "NEGATIVE_DENOMINATOR", message: `Net debt (${usd(nd)}) exceeds the DCF's enterprise value (${usd(d.enterpriseValue)}): no value is left per share, so it's not meaningful` };
  }
  if (value !== null) {
    let whyNoImplied: string | null = null;
    if (price === null) whyNoImplied = input("price")?.note?.message ?? "no close in this build";
    else if (price <= 0) whyNoImplied = `the close (${String(price)}) is not positive`;
    else if (implied === null) whyNoImplied = "no growth between −99% and +1,000% a year gives today's price";
    const excludes = base.inputs.filter((i) => i.note?.code === "INPUT_EXCLUDES").map((i) => `${i.name}: ${i.note?.message ?? ""}`);
    const parts = [...excludes, ...(whyNoImplied ? [`implied_growth: ${whyNoImplied}`] : [])];
    if (parts.length > 0) note = { code: excludes.length > 0 ? "INPUT_EXCLUDES" : "MISSING_INPUT", message: parts.join("; ") };
  }
  return { value_per_share: value, terminal_share: d.terminalShare, implied_growth: implied, note };
}

/** What `POST /api/valuation/{ticker}/dcf` answers, or an AssumptionError (a 422 with its sentences). */
export function mockDcf(base: S["DcfResponse"], request: S["DcfRequest"], cfg: Config): S["DcfResponse"] {
  const a = resolve(request.assumptions, cfg);
  if (request.set_by === "default" && !sameAssumptions(a, defaultsOf(cfg))) {
    throw new AssumptionError(["set_by 'default' means the configured defaults; these assumptions differ, so they are a choice: send set_by 'person' or 'agent'"]);
  }
  return { build_id: base.build_id, ticker: base.ticker, assumptions: a, set_by: request.set_by, result: result(base, a), inputs: base.inputs };
}

