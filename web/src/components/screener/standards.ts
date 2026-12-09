// Accounting standards in a list of results (principle 7, WT-55). The standard is the API's
// `accounting_standard` (`companies.taxonomy`: the taxonomy the financials were read from); this
// file only reads it and counts rows, so the screener can say when US GAAP and IFRS companies sit
// side by side.

import type { components } from "@/lib/api/types";
import type { Store } from "@/lib/data/snapshot";
import type { ResultRow } from "@/lib/screen/types";

export type Standard = components["schemas"]["Taxonomy"];

// `Taxonomy` is the contract's shared enum, so it also has `dei` (cover-page facts); the API
// documents `accounting_standard` as us-gaap or ifrs-full only, so dei is labelled but never warned on.
export const STANDARD_LABEL: Record<Standard, string> = { "us-gaap": "US GAAP", "ifrs-full": "IFRS", dei: "DEI" };

/**
 * A row's standard. Server rows carry it; the browser's live preview builds rows without it
 * (`lib/screen/engine.ts`), so those read the snapshot's column for the same company.
 */
export function standardOf(row: Pick<ResultRow, "cik" | "accounting_standard">, store: Store | null | undefined): Standard | null {
  if (row.accounting_standard !== undefined) return row.accounting_standard;
  const i = store?.index.get(row.cik);
  return i === undefined ? null : (store?.rows.accounting_standard?.[i] ?? null);
}

export type StandardMix = {
  /** Rows per standard; `none` counts companies with no XBRL facts (no standard to read). */
  counts: Record<Standard | "none", number>;
  /** Both US GAAP and IFRS companies are in the list. */
  mixed: boolean;
};

export function standardMix(rows: readonly Pick<ResultRow, "cik" | "accounting_standard">[], store: Store | null | undefined): StandardMix {
  const counts: StandardMix["counts"] = { "us-gaap": 0, "ifrs-full": 0, dei: 0, none: 0 };
  for (const r of rows) counts[standardOf(r, store) ?? "none"] += 1;
  return { counts, mixed: counts["us-gaap"] > 0 && counts["ifrs-full"] > 0 };
}
