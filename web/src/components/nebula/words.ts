// Nebula's codes in words (WT-69): why a debate ended with no action, why a holding was due for
// review, what a cited evidence item is. Codes are the engine's (contracts/enums.py); the words
// are the page's. A code the page doesn't know yet is shown as itself, never hidden.

import type { components } from "@/lib/api/types";

type S = components["schemas"];
export type Reason = S["NoActionReason"] | S["HoldReason"];
export type TriggerKind = S["ReviewTriggerKind"];

/** A reason as a clause, for a sentence: "No action: the filings' figures disagree with each other." */
export const REASON_LONG: Record<Reason, string> = {
  MISSING_DATA: "a figure the thesis would rest on is missing or not meaningful",
  STALE_DATA: "the latest filing or price is too old to act on",
  CONFLICTING_FILINGS: "the filings' figures disagree with each other",
  LOW_PROBABILITY: "the thesis is less likely than the fund's threshold asks",
  NO_NEW_EVIDENCE: "nothing is new since the last decision on the name",
  THESIS_INTACT: "something is new, and the thesis still stands",
};

/** A reason as a short label, for a list row: "Held · no new evidence". */
export const REASON_SHORT: Record<Reason, string> = {
  MISSING_DATA: "missing data",
  STALE_DATA: "stale data",
  CONFLICTING_FILINGS: "conflicting filings",
  LOW_PROBABILITY: "below the probability threshold",
  NO_NEW_EVIDENCE: "no new evidence",
  THESIS_INTACT: "thesis intact",
};

const words = (code: string) => code.toLowerCase().replaceAll("_", " ");
export const reasonLong = (r: string) => REASON_LONG[r as Reason] ?? words(r);
export const reasonShort = (r: string) => REASON_SHORT[r as Reason] ?? words(r);

/** Why a holding was due for review, as a heading; code's own sentence follows it. */
export const TRIGGER_TITLE: Record<TriggerKind, string> = {
  scheduled: "On schedule",
  new_evidence: "New filings",
  price_move: "A large price move",
  exit_trigger_near: "An exit trigger near or fired",
  brake_near: "Near the drawdown brake",
};
export const triggerTitle = (k: string) => TRIGGER_TITLE[k as TriggerKind] ?? words(k);

// ---------------------------------------------------------------------------------------------
// Evidence ids (WT-65): `kind:accession[:document:start-end]`, the item's filing and its place in
// the document by character offsets.

const EVIDENCE_KIND: Record<string, string> = {
  filing: "Filing",
  press_release: "Press release",
  guidance: "Outlook sentence",
  risk_heading_added: "Risk heading added",
  risk_heading_removed: "Risk heading removed",
};

export type EvidenceRef = { id: string; kind: string; accession: string | null; document: string | null; start: number | null; end: number | null };

const ACCESSION = /^\d{10}-\d{2}-\d{6}$/;

/** An evidence id read into its parts; an id of another shape keeps only its kind. */
export function evidenceRef(id: string): EvidenceRef {
  const [kind = id, accession, document, range] = id.split(":");
  const m = range?.match(/^(\d+)-(\d+)$/);
  return {
    id,
    kind: EVIDENCE_KIND[kind] ?? words(kind),
    accession: accession && ACCESSION.test(accession) ? accession : null,
    document: document || null,
    start: m ? Number(m[1]) : null,
    end: m ? Number(m[2]) : null,
  };
}
