"use client";

import { useSyncExternalStore } from "react";

// Motion only answers a change (PLAN.md §4.9): a count ticks, a panel slides in when opened, a
// fill gets one stamp. Reduced motion turns all of it off: globals.css stops every CSS animation
// and transition, and JS-driven motion (count ticks, chart transitions) checks this hook.

const QUERY = "(prefers-reduced-motion: reduce)";

function subscribe(notify: () => void): () => void {
  if (typeof matchMedia !== "function") return () => {};
  const mq = matchMedia(QUERY);
  mq.addEventListener("change", notify);
  return () => mq.removeEventListener("change", notify);
}

export function prefersReducedMotion(): boolean {
  return typeof matchMedia === "function" && matchMedia(QUERY).matches;
}

/** True when the user asked for reduced motion; false on the server. */
export function useReducedMotion(): boolean {
  return useSyncExternalStore(subscribe, prefersReducedMotion, () => false);
}
