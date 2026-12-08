import type { ReactNode } from "react";
import type { Place } from "@/lib/sky";

/**
 * A product panel's frame: a plain card, radius 18 (DUNE.md: no photos of places). It held a
 * photo in Lamplight; `photo` and `sizes` are still accepted so pages need no edit, and
 * are ignored. WT-62 can drop them.
 */
export function PhotoTile({ className = "", children }: { photo?: Place; sizes?: string; className?: string; children: ReactNode }) {
  return <div className={`rounded-tile bg-paper-sky px-8 py-11 shadow-card ring-1 ring-line ${className}`}>{children}</div>;
}
