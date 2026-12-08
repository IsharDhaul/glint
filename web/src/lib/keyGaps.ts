// The key figures a company doesn't have (WT-53, from WT-52's finding 9): the detail page shows
// "n/m" or "—" for them, and a person comparing them with the figures that remain deserves the
// reason in plain sight, not only in a tooltip. The reason is the build's own note, word for word.

import type { components } from "./api/types";
import { NOTE_DISPLAY } from "./notes";

type Metrics = components["schemas"]["CompanyResponse"]["metrics"];

export type Gap = { id: string; name: string; /** "n/m": not meaningful. "missing": no value could be had. */ kind: "n/m" | "missing"; reason: string };

/** Which of `ids` have no value, each with the build's reason (or the plain fact that none was recorded). */
export function keyGaps(metrics: Metrics, ids: string[], name: (id: string) => string): Gap[] {
  const out: Gap[] = [];
  for (const id of ids) {
    const m = metrics[id];
    if (m === undefined || (m.value !== null && m.value !== undefined)) continue;
    const display = m.note ? NOTE_DISPLAY[m.note.code] : null;
    out.push({
      id,
      name: name(id),
      kind: display?.shown === "n/m" ? "n/m" : "missing",
      reason: m.note?.message || display?.label || "No value, and the build recorded no reason.",
    });
  }
  return out;
}
