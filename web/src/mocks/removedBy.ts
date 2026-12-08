// FunnelStep.removed_by for the mock's universe step: the engine's `universe_counts_sql`
// (engine/glint/screen/compile.py) over the mock store. Rules run in the engine's order, only the
// ones the screen applies, and each company outside the universe counts under the first rule it
// fails, so the counts add up to the step's `removed`. A null fails a numeric bound, as in the
// engine's WHERE. Counting only: no figure is computed here.

import type { components } from "@/lib/api/types";
import type { Store } from "@/lib/data/snapshot";

type Universe = Required<components["schemas"]["Universe"]>;

type Rule = [key: string, passes: (i: number) => boolean];

function rules(store: Store, u: Universe): Rule[] {
  const r = store.rows;
  const bound = (col: string, op: ">=" | "<=", b: number | null | undefined): ((i: number) => boolean) | null => {
    if (b === null || b === undefined) return null;
    const c = store.col(col);
    return (i) => {
      const v = c?.[i];
      if (v === undefined || Number.isNaN(v)) return false;
      return op === ">=" ? v >= b : v <= b;
    };
  };
  const out: Rule[] = [["exchanges", (i) => r.exchange[i] != null && u.exchanges.includes(r.exchange[i] as never)]];
  if (u.sectors_include.length) out.push(["sectors_include", (i) => u.sectors_include.includes(r.sector[i] as never)]);
  if (u.sectors_exclude.length) out.push(["sectors_exclude", (i) => !u.sectors_exclude.includes(r.sector[i] as never)]);
  if (u.exclude_kinds.length) out.push(["exclude_kinds", (i) => !u.exclude_kinds.includes(r.kind[i] as never)]);
  if (!u.include_foreign_filers) out.push(["include_foreign_filers", (i) => !r.is_foreign_filer[i]]);
  if (!u.include_stale) out.push(["include_stale", (i) => !r.is_stale[i]]);
  if (!u.include_no_facts) out.push(["include_no_facts", (i) => Boolean(r.has_facts[i])]);
  const bounds: [string, string, ">=" | "<=", number | null | undefined][] = [
    ["market_cap_min", "market_cap", ">=", u.market_cap_min],
    ["market_cap_max", "market_cap", "<=", u.market_cap_max],
    ["avg_dollar_volume_min", "avg_dollar_volume_3m", ">=", u.avg_dollar_volume_min],
    ["max_days_since_filing", "days_since_filing", "<=", u.max_days_since_filing],
  ];
  for (const [key, col, op, b] of bounds) {
    const test = bound(col, op, b);
    if (test) out.push([key, test]);
  }
  return out;
}

/** Companies outside the universe, by the first rule each fails, in the engine's rule order. */
export function universeRemovedBy(store: Store, u: Universe): Record<string, number> {
  const rs = rules(store, u);
  const counts: Record<string, number> = Object.fromEntries(rs.map(([k]) => [k, 0]));
  for (let i = 0; i < store.n; i++) {
    const failed = rs.find(([, passes]) => !passes(i));
    if (failed) counts[failed[0]] = (counts[failed[0]] ?? 0) + 1;
  }
  return counts;
}
