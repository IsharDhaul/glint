import type { components } from "@/lib/api/types";
import { formatValue } from "@/lib/format";
import { DEFAULT_EXCHANGES, DEFAULT_UNIVERSE, effectiveUniverse } from "./defaults";

type Universe = components["schemas"]["Universe"];
type Kind = components["schemas"]["Kind"];

export type UniverseChip = {
  key: keyof Universe | "scope";
  label: string;
  /** Patch that removes this rule (back to "no limit"), or null if the rule can't be removed. */
  clear: Partial<Universe> | null;
};

const KIND_LABEL: Record<Kind, string> = { spac: "SPACs", fund: "funds", shell: "shells", no_common_equity: "no-common", operating: "operating", synthetic: "synthetic" };

function sameSet<T>(a: readonly T[], b: readonly T[]): boolean {
  return a.length === b.length && a.every((x) => b.includes(x));
}

/**
 * The universe as chips for the top bar (SPEC §3.2), in a stable order. Every rule that
 * narrows the universe gets a chip, so the screen never hides what it leaves out (principle 6).
 */
export function universeChips(u: Universe | undefined): UniverseChip[] {
  const e = effectiveUniverse(u);
  const chips: UniverseChip[] = [{ key: "scope", label: "US", clear: null }];

  chips.push({
    key: "exchanges",
    label: sameSet(e.exchanges, DEFAULT_EXCHANGES) ? "US exchanges" : e.exchanges.join(" + "),
    clear: sameSet(e.exchanges, DEFAULT_EXCHANGES) ? null : { exchanges: DEFAULT_EXCHANGES },
  });
  if (e.exclude_kinds.length > 0) {
    chips.push({ key: "exclude_kinds", label: `ex-${e.exclude_kinds.map((k) => KIND_LABEL[k] ?? k).join("/")}`, clear: { exclude_kinds: [] } });
  }
  if (e.sectors_include.length > 0) {
    chips.push({ key: "sectors_include", label: `Only ${e.sectors_include.join(", ")}`, clear: { sectors_include: [] } });
  }
  if (e.sectors_exclude.length > 0) {
    chips.push({ key: "sectors_exclude", label: `ex-${e.sectors_exclude.join(", ")}`, clear: { sectors_exclude: [] } });
  }
  if (e.market_cap_min !== null && e.market_cap_max !== null) {
    chips.push({
      key: "market_cap_min",
      label: `${formatValue("usd", e.market_cap_min)}–${formatValue("usd", e.market_cap_max)}`,
      clear: { market_cap_min: null, market_cap_max: null },
    });
  } else if (e.market_cap_min !== null) {
    chips.push({ key: "market_cap_min", label: `≥ ${formatValue("usd", e.market_cap_min)}`, clear: { market_cap_min: null } });
  } else if (e.market_cap_max !== null) {
    chips.push({ key: "market_cap_max", label: `≤ ${formatValue("usd", e.market_cap_max)}`, clear: { market_cap_max: null } });
  }
  if (e.avg_dollar_volume_min !== null) {
    chips.push({
      key: "avg_dollar_volume_min",
      label: `≥ ${formatValue("usd", e.avg_dollar_volume_min)}/day`,
      clear: { avg_dollar_volume_min: null },
    });
  }
  if (!e.include_foreign_filers) chips.push({ key: "include_foreign_filers", label: "ex-foreign filers", clear: { include_foreign_filers: true } });
  if (!e.include_stale) chips.push({ key: "include_stale", label: "ex-stale", clear: { include_stale: true } });
  if (!e.include_no_facts) chips.push({ key: "include_no_facts", label: "ex-no XBRL", clear: null });
  if (e.max_days_since_filing !== null) {
    chips.push({
      key: "max_days_since_filing",
      label: `filed ≤ ${formatValue("days", e.max_days_since_filing)} ago`,
      clear: { max_days_since_filing: null },
    });
  }
  return chips;
}

export { DEFAULT_UNIVERSE };
