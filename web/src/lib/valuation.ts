// The valuation sliders' pure logic (WT-53 step 1). The ranges, defaults and the minimum gap come
// from the server's config (GET /api/valuation/config), never from here; this file only decides
// what a slider may be set to given the others, and when moving them can change anything. The
// DCF itself is computed by the server.

import type { components } from "./api/types";
import { formatCount, formatFrac } from "./format";

type S = components["schemas"];
export type Config = S["DcfConfigResponse"];
export type Response = S["DcfResponse"];

export type Choice = { growth: number; discount_rate: number; terminal_growth: number; years: number };
export type Field = keyof Choice;
export const FIELDS: Field[] = ["growth", "discount_rate", "terminal_growth", "years"];

export const LABEL: Record<Field, string> = { growth: "Growth", discount_rate: "Discount rate", terminal_growth: "Terminal growth", years: "Years explicit" };
export const HINT: Record<Field, string> = {
  growth: "free cash flow growth a year, for the explicit years",
  discount_rate: "what a dollar of future cash flow is worth today",
  terminal_growth: "growth a year for ever after the explicit years",
  years: "years of cash flow modelled one by one",
};

/** How far one key press or one notch moves a slider: half a percentage point, or a year. A way to
 * point at a value, not a limit (the limits are the config's). */
export const STEP: Record<Field, number> = { growth: 0.005, discount_rate: 0.005, terminal_growth: 0.005, years: 1 };

const rangeOf = (cfg: Config, f: Field) => (f === "years" ? cfg.years : cfg[f]);
const clean = (x: number) => Math.round(x * 1e6) / 1e6; // 0.1 + 0.2 stays 0.3

export const defaultsOf = (cfg: Config): Choice => ({
  growth: cfg.growth.default,
  discount_rate: cfg.discount_rate.default,
  terminal_growth: cfg.terminal_growth.default,
  years: cfg.years.default,
});

export const sameChoice = (a: Choice, b: Choice): boolean => FIELDS.every((f) => Math.abs(a[f] - b[f]) < 1e-9);

/** What each slider may be set to now: the config's range, narrowed so the discount rate stays at
 * least the minimum gap above terminal growth (the server would refuse the pair otherwise). */
export function bounds(choice: Choice, cfg: Config): Record<Field, { min: number; max: number }> {
  const out = Object.fromEntries(FIELDS.map((f) => [f, { min: rangeOf(cfg, f).min, max: rangeOf(cfg, f).max }])) as Record<Field, { min: number; max: number }>;
  out.discount_rate.min = Math.max(out.discount_rate.min, clean(choice.terminal_growth + cfg.min_discount_minus_terminal));
  out.terminal_growth.max = Math.min(out.terminal_growth.max, clean(choice.discount_rate - cfg.min_discount_minus_terminal));
  return out;
}

/** `choice` with `field` set to `raw`: snapped to its step, then held inside its bounds. */
export function setField(choice: Choice, field: Field, raw: number, cfg: Config): Choice {
  const step = STEP[field];
  const { min, max } = bounds(choice, cfg)[field];
  const snapped = clean(Math.round(raw / step) * step);
  return { ...choice, [field]: Math.min(max, Math.max(min, snapped)) };
}

/** A slider's value in words: "5%", "10 years". */
export const valueText = (f: Field, v: number): string => (f === "years" ? `${formatCount(v)} ${v === 1 ? "year" : "years"}` : formatFrac(v));

/** A slider's range in words: "from −10% to 25%". */
export const rangeText = (f: Field, b: { min: number; max: number }): string => `${valueText(f, b.min)} to ${valueText(f, b.max)}`;

export const requestFor = (c: Choice): S["DcfRequest"] => ({ assumptions: { ...c }, set_by: "person" });

const SECTOR_OR_BASIS = new Set(["NOT_APPLICABLE_SECTOR", "FOREIGN_PRICE_BASIS"]);

/**
 * Whether moving the sliders can change this company's answer. A DCF that is n/m because free
 * cash flow isn't positive, a sector it doesn't suit, a foreign price basis or a missing input
 * stays n/m on any assumptions; one that is n/m because net debt outweighs the value is cured by
 * a higher growth rate, so its sliders stay live. The reason shown is the server's own note.
 */
export function slidersCanHelp(r: Response): boolean {
  if (r.result.value_per_share !== null) return true;
  const code = r.result.note?.code;
  if (code === undefined || SECTOR_OR_BASIS.has(code) || code === "MISSING_INPUT") return false;
  const fcf = r.inputs.find((i) => i.name === "fcf_ttm")?.value ?? null;
  return fcf !== null && fcf > 0;
}
