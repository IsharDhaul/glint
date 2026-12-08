"use client";

import { useSyncExternalStore } from "react";

// Motion only answers a change (PLAN.md §4.9): a count ticks, a panel slides in when opened, a
// fill gets one stamp. Reduced motion turns all of it off: globals.css (system setting) and
// components/sky/sky.css (Settings toggle) stop every CSS animation and transition, and JS-driven
// motion (count ticks, chart transitions, the sky) checks this hook.

const QUERY = "(prefers-reduced-motion: reduce)";

// Two ways to ask (docs/design/MOTION.md §12): the system setting, or the "Reduce motion" toggle in
// Settings, which sets data-motion="reduce" on <html> (lib/prefs.ts) for people who have not set it
// in the system. Either one is enough.
function subscribe(notify: () => void): () => void {
  if (typeof matchMedia !== "function") return () => {};
  const mq = matchMedia(QUERY);
  mq.addEventListener("change", notify);
  const toggle = new MutationObserver(notify);
  toggle.observe(document.documentElement, { attributes: true, attributeFilter: ["data-motion"] });
  return () => {
    mq.removeEventListener("change", notify);
    toggle.disconnect();
  };
}

export function prefersReducedMotion(): boolean {
  if (typeof document !== "undefined" && document.documentElement.dataset.motion === "reduce") return true;
  return typeof matchMedia === "function" && matchMedia(QUERY).matches;
}

/** True when the user asked for reduced motion, in the system or in Settings; false on the server. */
export function useReducedMotion(): boolean {
  return useSyncExternalStore(subscribe, prefersReducedMotion, () => false);
}

// Lamplight's motion (docs/design/HANDOFF.md §2). Five rules:
// 1. Motion shows a change: something arrived, moved or was recalculated.
// 2. Real figures change only when a build or a close lands, or the user edits something.
// 3. A preview may replay sample data only while on screen, labelled, pausable, three loops at most
//    (components/ui/PreviewFrame).
// 4. Reduced motion removes all movement (globals.css for CSS, MotionConfig for Motion).
// 5. Animate only transform and opacity; never lay out inside a virtualised table.
// Durations mirror the --dur-* tokens in app/tokens.css, in seconds for Motion.

export const EASE_OUT = [0.2, 0.8, 0.2, 1] as const;
export const EASE_IN_OUT = [0.6, 0, 0.2, 1] as const;

export const DUR = { quick: 0.12, move: 0.22, shared: 0.32, count: 0.4, reveal: 0.5 } as const;

/** A panel or popover arriving because the user opened it. */
export const ENTER = { initial: { opacity: 0, y: 4 }, animate: { opacity: 1, y: 0 }, transition: { duration: DUR.move, ease: EASE_OUT } } as const;

/** A section entering the viewport, once. Stagger children by REVEAL_STAGGER, five at most. */
export const REVEAL = {
  initial: { opacity: 0, y: 12 },
  whileInView: { opacity: 1, y: 0 },
  viewport: { once: true, amount: 0.3 },
  transition: { duration: DUR.reveal, ease: EASE_OUT },
} as const;
export const REVEAL_STAGGER = 0.06;

/** A shared element moving between two places (a results row into the detail header). */
export const SHARED = { duration: DUR.shared, ease: EASE_IN_OUT } as const;
