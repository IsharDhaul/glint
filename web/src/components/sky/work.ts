// Nebula at work (docs/design/MOTION.md §9): what the sky does for each state a caller sets with
// useSky().setWork(state, target). Pure: the state machine and its timings, no DOM. The signature
// and its rules are recorded in docs/decisions/WT-58.md; WT-59 and WT-60 build on them.

import { bezierAt, clamp } from "@/lib/motion/spring";
import { CURVE, DURATION } from "@/lib/motion/tokens";

export type SkyWork = "idle" | "sent" | "streaming" | "done" | "failed";

export const SKY_WORK: readonly SkyWork[] = ["idle", "sent", "streaming", "done", "failed"];

/** The sky's working state. `T` is whatever stands for the target's box (a cached record). */
export interface WorkState<T> {
  state: SkyWork;
  /** sent, streaming: the prompt bar. done: the result. After done settles: the result, held. */
  target: T | null;
  /** Seconds (the sky's clock) when this state began. */
  since: number;
  /** Seconds when the dust began to tighten: `sent`, or `streaming` if it came first. */
  tightSince: number;
  /** True once `done` has settled back to idle and the result is only held, not worked on. */
  held: boolean;
}

export const IDLE_WORK: WorkState<never> = { state: "idle", target: null, since: 0, tightSince: 0, held: false };

const working = (s: SkyWork): boolean => s === "sent" || s === "streaming";

/**
 * The state after a setWork call. The last call wins. `sent` and `streaming` need a target: one
 * given now, or the one already being worked on; with neither, the call changes nothing.
 * `target` undefined means "not given"; null means "given, but its element is gone".
 */
export function nextWork<T>(prev: WorkState<T>, state: SkyWork, target: T | null | undefined, now: number): WorkState<T> {
  switch (state) {
    case "sent":
    case "streaming": {
      const kept = working(prev.state) ? prev.target : null;
      const to = target ?? kept;
      if (!to) return prev;
      // Tightening carries on from `sent` into `streaming` on the same target; it does not restart.
      const carried = working(prev.state) && prev.target === to;
      return { state, target: to, since: carried && prev.state === state ? prev.since : now, tightSince: carried ? prev.tightSince : now, held: false };
    }
    case "done":
      return { state: "done", target: target ?? null, since: now, tightSince: now, held: false };
    case "failed":
    case "idle":
      return { state, target: null, since: now, tightSince: now, held: false };
  }
}

/** Seconds `done` lasts before the sky returns to idle by itself: `scene`. */
export const DONE_SECONDS = DURATION.scene / 1000;

/**
 * The state as time passes: `done` returns to `idle` after `scene`, keeping the result as a held
 * target so the dust does not scatter the moment it arrives. Returns `prev` when nothing changes.
 */
export function settleWork<T>(prev: WorkState<T>, now: number): WorkState<T> {
  if (prev.state === "done" && now - prev.since >= DONE_SECONDS) return { state: "idle", target: prev.target, since: now, tightSince: now, held: prev.target !== null };
  return prev;
}

/**
 * A target whose element has gone (unmounted, or hidden) counts as no target: the sky returns to
 * idle rather than pointing at something else. Returns `prev` when the target is still there.
 */
export function lostWork<T>(prev: WorkState<T>, gone: boolean, now: number): WorkState<T> {
  return prev.target !== null && gone ? { state: "idle", target: null, since: now, tightSince: now, held: false } : prev;
}

/** Let go of a held result (something else was chosen, or it left the window). */
export function releaseWork<T>(prev: WorkState<T>, now: number): WorkState<T> {
  return prev.held ? { state: "idle", target: null, since: now, tightSince: now, held: false } : prev;
}

/**
 * How far the dust has tightened onto the target's edge, 0 to 1: over `slow` along the standard
 * curve while sent or streaming, 0 otherwise.
 */
export function workTight<T>(work: WorkState<T>, now: number): number {
  if (!working(work.state)) return 0;
  return bezierAt(CURVE.standard, clamp((now - work.tightSince) / (DURATION.slow / 1000), 0, 1));
}

/** Orbit speed, as a multiple of the idle drift: doubles as the dust tightens. */
export function workOrbit<T>(work: WorkState<T>, now: number): number {
  return 1 + workTight(work, now);
}

/** True while the working target outranks the focus registry. */
export function workLeads<T>(work: WorkState<T>): boolean {
  return work.target !== null && (working(work.state) || work.state === "done");
}

/** Seconds into streaming, for the travelling point; -1 when not streaming. */
export function streamingFor<T>(work: WorkState<T>, now: number): number {
  return work.state === "streaming" && work.target !== null ? now - work.since : -1;
}
