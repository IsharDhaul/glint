// A holding's latest thesis (WT-69 step 2), read from the debates on its name. The decision fields
// are the analyst's (WT-64): its probability and range are Nebula's estimates, its kill criteria
// and key unknowns its choices. Nothing here computes a figure; it picks which stored turn says
// what, newest first, and keeps where each part came from.

import type { components } from "@/lib/api/types";
import type { Debate, Turn } from "@/lib/room";

type S = components["schemas"];
export type Summary = S["DebateSummary"];

const when = (iso: string) => {
  const t = Date.parse(iso);
  return Number.isFinite(t) ? t : 0;
};

/**
 * Debates on one name that have finished, newest first by when they opened. Ids are random, so
 * two opened in the same instant are ordered by id only to keep the order stable, not as a time.
 */
export function debatesOn(ticker: string, list: readonly Summary[]): Summary[] {
  return list.filter((d) => d.ticker === ticker && d.status !== "running").sort((a, b) => when(b.created_at) - when(a.created_at) || b.id.localeCompare(a.id));
}

/** How many debates on one name are read to find its thesis. */
export const THESIS_DEPTH = 4;

export type Sourced<T> = { value: T; debate: Debate; turn: Turn };
export type Estimate = { p: number; upside: number | null; downside: number | null };

export type Thesis = {
  estimate: Sourced<Estimate> | null;
  kill: Sourced<S["KillCriterion"][]> | null;
  unknowns: Sourced<S["KeyUnknown"][]> | null;
  /** The newest debate that says any of the above; not always the newest debate on the name. */
  latest: Debate;
  /** The newest holding review on the name, if any. */
  review: Debate | null;
};

/** The analyst's turns that answered, last first. */
const analystTurns = (d: Debate): Turn[] =>
  [...d.turns].filter((t) => t.agent === "analyst" && !t.withheld && t.output !== null).sort((a, b) => b.order - a.order);

/**
 * Each part of the thesis from the newest analyst turn that states it, across the debates given
 * (newest first). Null when no debate states any part: a debate stored before WT-64 has none.
 */
export function latestThesis(debates: readonly Debate[]): Thesis | null {
  let estimate: Thesis["estimate"] = null;
  let kill: Thesis["kill"] = null;
  let unknowns: Thesis["unknowns"] = null;
  let latest: Debate | null = null;
  for (const debate of debates) {
    for (const turn of analystTurns(debate)) {
      const found = { debate, turn };
      if (!estimate && turn.p_thesis != null) estimate = { ...found, value: { p: turn.p_thesis, upside: turn.upside ?? null, downside: turn.downside ?? null } };
      if (!kill && turn.kill_criteria && turn.kill_criteria.length > 0) kill = { ...found, value: turn.kill_criteria };
      if (!unknowns && turn.key_unknowns && turn.key_unknowns.length > 0) unknowns = { ...found, value: turn.key_unknowns };
      if (!latest && (estimate || kill || unknowns)) latest = debate;
    }
  }
  if (!latest) return null;
  return { estimate, kill, unknowns, latest, review: debates.find((d) => d.kind === "review") ?? null };
}

/**
 * A proposal debate's revision that code did not compare with the probability threshold: since
 * 2026-12-11 `abstain.min_p_thesis` applies to the analyst's first proposal only, so a revision's
 * probability is shown with that said, never as a pass. A revision forced to no action with the
 * threshold named was stored under the earlier rule, when revisions were compared, and is shown as
 * it was decided. A holding review is not a proposal debate: there only an add is compared.
 */
export function uncheckedRevision(turn: Turn, debate: Debate): boolean {
  if (debate.kind === "review" || turn.agent !== "analyst") return false;
  if (!debate.turns.some((t) => t.agent === "analyst" && t.order < turn.order)) return false;
  const na = turn.no_action;
  return !(na?.forced && na.min_p_thesis != null);
}

/** The turn in a debate that ended it with no action, if one did. */
export const noActionTurn = (d: Debate): Turn | null => [...d.turns].sort((a, b) => b.order - a.order).find((t) => t.no_action) ?? null;

/** A holding review that ended with no action: a hold (WT-66; the holding stays as it is). */
export const isHold = (d: { kind?: string; status: string }) => d.kind === "review" && d.status === "no_action";
