// The annual report page's pure helpers (WT-45): cutting an excerpt around the phrases marked
// inside it, grouping risk headings, and sizing sections. Text is never changed, only arranged.

import type { components } from "./api/types";

type S = components["schemas"];
export type FilingText = S["FilingText"];
export type Excerpt = S["Excerpt"];
export type SectionInfo = S["SectionInfo"];

export type Run = { text: string; mark: boolean };

/** An excerpt cut into plain and marked runs: `inner` are excerpts inside it (a percentage, a date), by document offset. */
export function marked(outer: Excerpt, inner: readonly Excerpt[]): Run[] {
  const spans = inner
    .filter(
      (x) =>
        x.document === outer.document &&
        x.start >= outer.start &&
        x.end <= outer.end &&
        x.end > x.start,
    )
    .map((x) => ({ start: x.start - outer.start, end: x.end - outer.start }))
    .sort((a, b) => a.start - b.start);
  const out: Run[] = [];
  let at = 0;
  for (const s of spans) {
    if (s.start < at) continue; // overlapping: keep the first, never guess
    if (s.start > at)
      out.push({ text: outer.text.slice(at, s.start), mark: false });
    out.push({ text: outer.text.slice(s.start, s.end), mark: true });
    at = s.end;
  }
  if (at < outer.text.length)
    out.push({ text: outer.text.slice(at), mark: false });
  return out;
}

export type RiskGroup = { title: string | null; risks: string[] };

/** Risk headings as the filing groups them: a level-1 heading opens a group, level-2 headings are its risks. */
export function riskGroups(headings: FilingText["risk_headings"]): RiskGroup[] {
  const groups: RiskGroup[] = [];
  for (const h of headings) {
    if (h.level === 1) groups.push({ title: h.excerpt.text, risks: [] });
    else {
      if (groups.length === 0) groups.push({ title: null, risks: [] });
      groups.at(-1)!.risks.push(h.excerpt.text);
    }
  }
  return groups;
}

/** A section's title by key ("1A" → "Item 1A. Risk Factors"), or the key itself. */
export function sectionTitle(f: FilingText, key: string | null): string {
  if (key === null) return "Outside the numbered sections";
  return f.sections.find((s) => s.key === key)?.title ?? key;
}

/** Sections with their length in characters and their share of the longest one (for the bars). */
export function sectionSizes(
  f: FilingText,
): { section: SectionInfo; chars: number; share: number }[] {
  const sized = f.sections.map((section) => ({
    section,
    chars: Math.max(0, section.end - section.start),
  }));
  const max = Math.max(1, ...sized.map((s) => s.chars));
  return sized.map((s) => ({ ...s, share: s.chars / max }));
}

/** Keywords that were found, most mentions first; and the ones searched for and not found. */
export function keywordSplit(f: FilingText): {
  found: NonNullable<FilingText["keywords"]>;
  absent: string[];
} {
  const all = f.keywords ?? [];
  return {
    found: all
      .filter((k) => k.total > 0)
      .sort((a, b) => b.total - a.total || a.keyword.localeCompare(b.keyword)),
    absent: all.filter((k) => k.total === 0).map((k) => k.keyword),
  };
}

const NULL_REASON: Record<
  S["FilingText"]["one_liner_null_reason"] & string,
  string
> = {
  no_section: "The section that would hold this wasn't found in the filing.",
  not_in_form: "This kind of filing has no such section.",
  not_found: "The section is there, but nothing in it matched.",
  too_long: "The first sentence is too long to be a one-line description.",
};
export const nullReasonText = (r: string | null | undefined): string =>
  r && r in NULL_REASON
    ? NULL_REASON[r as keyof typeof NULL_REASON]
    : "Not found in this filing.";
