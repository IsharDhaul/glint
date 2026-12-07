// The Lab's pure helpers (WT-49): recorded sample data cut into the steps a preview replays.
// Every step is something the engine recorded or computed; nothing here writes a word or a number.

import type { components } from "./api/types";
import { eventSentence, type LedgerEvent } from "./fund";
import { timeline, type Debate, type Step } from "./room";
import type { Report, Section } from "./research";

type S = components["schemas"];
export type Usage = S["UsageResponse"];

/** The recorded report's written sections, in order. A section without words isn't a step. */
export function writtenSections(report: Report): Section[] {
  return report.sections.filter((s) => !!s.text);
}

/** A section's opening paragraph: enough to see the words arrive. The whole text is the report's. */
export function opening(section: Section): string {
  return (section.text ?? "").split(/\n{2,}/)[0] ?? "";
}

/** A recorded debate in the order it happened: turns, with the mandate checks between them. */
export function debateSteps(debate: Debate): Step[] {
  return timeline(debate);
}

/** One day of the digest: what the fund did, in the ledger's own sentences, and its value at the close. */
export type DigestDay = { session: string; lines: string[]; value: string | null };

/**
 * The sample fund's ledger as daily digests: each session with an order or a fill, with that
 * session's value line. Quiet days (a value and nothing else) are left out: a digest is for
 * days when something happened.
 */
export function digestDays(events: readonly LedgerEvent[]): DigestDay[] {
  const days = new Map<string, DigestDay>();
  for (const e of events) {
    if (!e.session) continue;
    if (e.event_type === "order" || e.event_type === "fill") {
      const day = days.get(e.session) ?? { session: e.session, lines: [], value: null };
      day.lines.push(eventSentence(e));
      days.set(e.session, day);
    }
  }
  for (const e of events) {
    const day = e.session ? days.get(e.session) : undefined;
    if (day && e.event_type === "nav") day.value = eventSentence(e);
  }
  return [...days.values()].sort((a, b) => a.session.localeCompare(b.session));
}
