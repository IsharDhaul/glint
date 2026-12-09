// Rise-on-enter, scrubbed (docs/design/MOTION.md §5): a card rises 22 px and fades in over the
// last 30% of the window's height, tied to scroll, so scrolling back reverses it. Pure maths for
// components/ui/Reveal; the CSS path and the motion-value path both read these numbers.

import { clamp } from "@/lib/motion/spring";

export const REVEAL = {
  /** How far it rises, px. */
  rise: 22,
  /** The stretch of scroll it takes, as a fraction of the window's height. */
  zone: 0.3,
  /** A stretch shorter than this, px, is too abrupt to scrub: the element just shows. */
  minReach: 48,
} as const;

export type RevealMode =
  /** Shown, no motion: content in the first window at the top of the page never waits. */
  | "rest"
  /** Tied to scroll. */
  | "scrub";

export interface RevealPlan {
  mode: RevealMode;
  /** Px of scroll from the element's top entering the window to fully shown. */
  reach: number;
}

/**
 * How an element at page position `top` reveals. The stretch is 30% of the window's height, or
 * what is left of the page if that is less, so the last card on a page still reaches full
 * opacity at the bottom (MOTION.md §13).
 */
export function revealPlan(top: number, viewH: number, pageH: number): RevealPlan {
  if (top < viewH) return { mode: "rest", reach: 0 };
  // What is left of the page, less a pixel: boxes and scroll limits are fractional, and a stretch
  // even half a pixel too long would leave the last card at 0.999.
  const reach = Math.min(Math.round(viewH * REVEAL.zone), Math.floor(pageH - top) - 1);
  return reach < REVEAL.minReach ? { mode: "rest", reach: 0 } : { mode: "scrub", reach };
}

/** 0 hidden to 1 shown, for an element whose top is at page position `top`. Linear in scroll. */
export function revealProgress(top: number, reach: number, scroll: number, viewH: number): number {
  return reach > 0 ? clamp((scroll + viewH - top) / reach, 0, 1) : 1;
}

/** The style at a progress: opacity, and how far below its place it sits, px. */
export function revealStyle(progress: number): { opacity: number; y: number } {
  const p = clamp(progress, 0, 1);
  return { opacity: p, y: (1 - p) * REVEAL.rise };
}
