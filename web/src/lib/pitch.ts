// The pitch canvas's pure helpers (WT-47): which of a report's figures a slide shows, and the
// sizing in words. A pitch holds no numbers of its own: every figure is a claim from its report,
// and the size is the limit checker's.

import type { components } from "./api/types";
import { formatCount, formatFrac } from "./format";
import type { Claim, Report } from "./research";

type S = components["schemas"];
export type Pitch = S["Pitch"];
export type PitchSection = S["PitchSection"];
export type PitchSummary = S["PitchSummary"];
export type Direction = S["Direction"];

export const SIDE: Record<Direction, string> = { long: "Long", short: "Short" };

/** Figures a slide shows before it says how many more the report holds. */
export const SLIDE_FIGURES = 6;

export type Slide = { section: PitchSection; shown: Claim[]; more: number };

/**
 * A slide's figures in report order. Fiscal-year history is one figure per metric (the latest
 * year), so a slide isn't ten rows of the same line item; the report has the whole series.
 */
export function slide(section: PitchSection, report: Report): Slide {
  const byId = new Map(report.claims.map((c) => [c.id, c]));
  const latest = new Map<string, Claim>();
  const order: string[] = [];
  for (const id of section.claim_ids) {
    const c = byId.get(id);
    if (!c) continue;
    const [kind, metric] = c.key.split(".");
    const slot = kind === "history" ? `history.${metric}` : c.key;
    const held = latest.get(slot);
    if (!held) order.push(slot);
    if (!held || (c.period_end ?? "") > (held.period_end ?? "")) latest.set(slot, c);
  }
  const all = order.map((k) => latest.get(k)!);
  return { section, shown: all.slice(0, SLIDE_FIGURES), more: section.claim_ids.length - Math.min(all.length, SLIDE_FIGURES) };
}

/** The sizing, as sentences. The size is the limit checker's, never a model's. */
export function sizingLines(pitch: Pick<Pitch, "sizing">): string[] {
  const s = pitch.sizing;
  if (!s) return ["There is no fund to size against yet. Start one with glint fund init."];
  if (!s.fund_can_act) return [`The fund can't act on this pitch: mandate version ${formatCount(s.mandate_version)} allows no shorts.`];
  return [`Largest size every limit allows: ${formatFrac(s.max_size)} of the fund.`, `Checked against mandate version ${formatCount(s.mandate_version)}. The mandate is checked again when an order is decided.`];
}

/** The newest pitch on the other side of the same report, if one was made. */
export function otherSide(pitches: readonly PitchSummary[], pitch: Pick<Pitch, "report_id" | "direction">): PitchSummary | null {
  return pitches.find((p) => p.report_id === pitch.report_id && p.direction !== pitch.direction) ?? null;
}

/** "3 figures, 7 more in the report", for the slide strip. */
export function slideCount(s: Slide): string {
  if (s.section.key === "sizing") return "From the mandate";
  if (s.shown.length === 0) return "No figures";
  return `${formatCount(s.shown.length)} ${s.shown.length === 1 ? "figure" : "figures"}`;
}
