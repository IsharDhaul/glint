import type { ElementType, ReactNode } from "react";

/**
 * Lamplight's depth (HANDOFF.md §2): surfaces rise toward the light.
 * - well: inset, darker than the ground. Chart beds, the deck canvas, transcripts.
 * - flat: the ground itself, no edge.
 * - card: paper with a hairline and a top highlight.
 * - lift: raised, with a ring and a deep soft shadow. Product panels over photos, overlays.
 */
export type SurfaceKind = "well" | "flat" | "card" | "lift";

const KIND: Record<SurfaceKind, string> = {
  well: "rounded-control bg-well",
  flat: "",
  card: "rounded-panel border border-line bg-paper shadow-card",
  lift: "rounded-sheet bg-raised shadow-lift",
};

export function Surface({ kind = "card", as: Tag = "div", className = "", children }: { kind?: SurfaceKind; as?: ElementType; className?: string; children: ReactNode }) {
  return <Tag className={`${KIND[kind]} ${className}`}>{children}</Tag>;
}
