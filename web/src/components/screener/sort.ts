// Secondary sort keys (WT-55): shift-click a header to add it as a tie-breaker (the DSL's
// `sort.then`, at most MAX_SORT_THEN keys after the first). The server applies the sort; the
// browser only builds the request.

import { effectiveSort, type SortDir } from "@/lib/screen/columns";
import type { Screen } from "@/lib/screen/types";

/** engine/glint/contracts/screen.py MAX_SORT_THEN. */
export const MAX_SORT_THEN = 2;

export type SortKey = { by: string; dir: SortDir };

/** Every key the server sorts by, in order (ticker ascending breaks what's left). */
export function sortKeys(screen: Screen): SortKey[] {
  const first = effectiveSort(screen);
  return [{ by: first.by, dir: first.dir }, ...(screen.sort?.then ?? []).map((k) => ({ by: k.by, dir: (k.dir ?? "desc") as SortDir }))];
}

/**
 * Shift-click on a header. The first key works as a plain click would (the caller's `plain`).
 * Another column becomes the next tie-breaker, starting descending for numbers and ascending for
 * text; shift-clicking it again flips it, and a third time removes it. With the tie-breakers
 * full, a new one replaces the last.
 */
export function nextSortShift(screen: Screen, column: string, numeric: boolean, plain: () => Screen["sort"]): Screen["sort"] {
  const [first, ...then] = sortKeys(screen);
  if (first!.by === column) return plain();
  const start: SortDir = numeric ? "desc" : "asc";
  const i = then.findIndex((k) => k.by === column);
  const next: SortKey[] =
    i === -1
      ? [...then.slice(0, MAX_SORT_THEN - 1), { by: column, dir: start }]
      : then[i]!.dir === start
        ? then.map((k, j) => (j === i ? { by: k.by, dir: start === "desc" ? "asc" : "desc" } : k))
        : then.filter((_, j) => j !== i);
  return { by: first!.by, dir: first!.dir, ...(next.length ? { then: next } : {}) };
}
