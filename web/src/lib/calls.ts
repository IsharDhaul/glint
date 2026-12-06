// The call reader's pure helpers (WT-46). Everything the reader shows as a number comes from the
// API's stress read; this module only arranges turns, evidence spans and labels for display.

import type { components } from "./api/types";

type S = components["schemas"];
export type Call = S["Call"];
export type Segment = Call["segments"][number];
export type StressRead = S["StressRead"];
export type EvidenceSpan = S["EvidenceSpan"];
export type CallSummary = S["CallSummary"];

/** The lexicon features the read marks in the transcript, in the order the reader offers them. */
export const FEATURES = ["hedging", "uncertainty", "deflection", "positive", "negative"] as const;
export type Feature = (typeof FEATURES)[number];
export const FEATURE_LABEL: Record<Feature, string> = {
  hedging: "Hedging",
  uncertainty: "Uncertainty",
  deflection: "Deflection",
  positive: "Positive",
  negative: "Negative",
};
/** What each lexicon counts, said plainly (shown under the picker). */
export const FEATURE_MEANS: Record<Feature, string> = {
  hedging: "Words that soften a claim, such as “might”, “somewhat” or “to a degree”.",
  uncertainty: "Words that say the outcome isn't known, such as “unpredictable” or “unclear”.",
  deflection: "Phrases that put an answer off, such as “we'll share more later”.",
  positive: "Upbeat words, such as “record”, “pleased” or “strong”.",
  negative: "Downbeat words, such as “decline”, “weak” or “headwind”.",
};

export const ANSWER_LABEL: Record<S["AnswerLabel"], string> = { answered: "Answered", partly_answered: "Partly answered", deflected: "Deflected" };

const words = (text: string): number => (text.trim() ? text.trim().split(/\s+/).length : 0);

/** One company's calls, oldest first, with the company's name. */
export function byCompany(calls: readonly CallSummary[]): { id: string; name: string; calls: CallSummary[] }[] {
  const map = new Map<string, { id: string; name: string; calls: CallSummary[] }>();
  for (const c of calls) {
    const g = map.get(c.company_id) ?? { id: c.company_id, name: c.company_name, calls: [] };
    g.calls.push(c);
    map.set(c.company_id, g);
  }
  return [...map.values()]
    .map((g) => ({ ...g, calls: [...g.calls].sort((a, b) => a.call_date.localeCompare(b.call_date)) }))
    .sort((a, b) => a.name.localeCompare(b.name));
}

/** "2026Q3" → "Q3 2026". */
export function quarterLabel(q: string): string {
  const m = /^(\d{4})Q([1-4])$/.exec(q);
  return m ? `Q${m[2]} ${m[1]}` : q;
}

/** A feature's rate, percentile and null reason for a section ("prepared", "qa") or the Q&A − prepared gap (null). */
export function featureOf(read: StressRead, name: string, section: "prepared" | "qa" | null) {
  const key = section === null ? `${name}_qa_minus_prepared` : name;
  return read.features.find((f) => f.name === key && f.section === section) ?? null;
}

/** Where each turn sits along the call, measured in words: start and width as fractions of the whole. */
export function layout(segments: readonly Segment[]): Map<number, { start: number; width: number; words: number }> {
  const counts = segments.map((s) => words(s.text));
  const total = counts.reduce((a, b) => a + b, 0) || 1;
  const out = new Map<number, { start: number; width: number; words: number }>();
  let at = 0;
  segments.forEach((s, i) => {
    out.set(s.order, { start: at / total, width: counts[i]! / total, words: counts[i]! });
    at += counts[i]!;
  });
  return out;
}

/** Where one marked word sits along the call (0..1): its turn's start plus its place inside the turn. */
export function spanPosition(span: EvidenceSpan, segments: readonly Segment[], where: ReturnType<typeof layout>): number | null {
  const seg = segments.find((s) => s.order === span.segment_order);
  const box = where.get(span.segment_order);
  if (!seg || !box) return null;
  const inside = seg.text.length ? Math.min(1, Math.max(0, span.start / seg.text.length)) : 0;
  return box.start + box.width * inside;
}

/** How many other marks sit within `reach` of each mark: clusters draw as thicker fog. */
export function crowding(positions: readonly number[], reach = 0.02): number[] {
  return positions.map((p, i) => positions.reduce((n, q, j) => (i !== j && Math.abs(p - q) <= reach ? n + 1 : n), 0));
}

export type Run = { text: string; mark: boolean };

/** A turn's text cut into plain and marked runs for one feature. Spans that overlap or fall outside the text are skipped. */
export function runs(text: string, spans: readonly EvidenceSpan[]): Run[] {
  const sorted = [...spans].sort((a, b) => a.start - b.start);
  const out: Run[] = [];
  let at = 0;
  for (const s of sorted) {
    if (s.start < at || s.end <= s.start || s.end > text.length) continue;
    if (s.start > at) out.push({ text: text.slice(at, s.start), mark: false });
    out.push({ text: text.slice(s.start, s.end), mark: true });
    at = s.end;
  }
  if (at < text.length) out.push({ text: text.slice(at), mark: false });
  return out;
}

export type Question = { number: number; order: number; analyst: string; firm: string | null; label: S["AnswerLabel"] | null; answerOrder: number | null };

/** The analysts' questions in order, with the classifier's label where the build has one. */
export function questions(call: Call, read: StressRead | undefined): Question[] {
  const side = new Map(call.participants.map((p) => [p.name, p]));
  const labels = new Map((read?.questions ?? []).map((q) => [q.question_order, q]));
  return call.segments
    .filter((s) => s.section === "qa" && side.get(s.speaker)?.side === "analyst")
    .map((s, i) => {
      const who = side.get(s.speaker);
      const firm = who?.role.replace(/^Analyst,\s*/, "") ?? null;
      const l = labels.get(s.order);
      return { number: i + 1, order: s.order, analyst: s.speaker, firm: firm && firm !== who?.role ? firm : null, label: l?.label ?? null, answerOrder: l?.answer_order ?? null };
    });
}
