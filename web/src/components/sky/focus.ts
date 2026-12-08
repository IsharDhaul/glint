// Which box the sky points at (docs/design/MOTION.md §4 and §10): the hovered one first, else the
// one nearest the centre of the window, else none. Pure: cached boxes and the pointer in, a choice
// out. The frame calls it; it reads no layout.

import type { Box } from "@/lib/motion/boxes";

export const FOCUS = {
  /** The line the reader's eye rests on, as a fraction of the window's height. */
  centre: 0.46,
  /** A box this far from the centre line (as a fraction of the window's height) has no pull at all. */
  range: 0.7,
  /** Below this pull nothing is near enough to point at. */
  minPull: 0.05,
  /** The current choice keeps this much extra pull, so two boxes at equal distance do not flicker. */
  sticky: 0.08,
} as const;

/** One registered box, as the frame sees it. */
export interface FocusCandidate {
  id: number;
  /** Page coordinates, from the cache. */
  box: Box;
  /** The box has been measured and has a size. */
  has: boolean;
  /** Keyboard focus is inside it: the keyboard's equivalent of hover. */
  focused: boolean;
}

export interface FocusView {
  scrollY: number;
  viewW: number;
  viewH: number;
  pointerX: number;
  pointerY: number;
  pointerOn: boolean;
}

/** How strongly a box at this window position pulls: 1 on the centre line, 0 at `range` away. */
export function pull(top: number, height: number, viewH: number): number {
  return 1 - Math.abs(top + height / 2 - viewH * FOCUS.centre) / (viewH * FOCUS.range);
}

/**
 * The box to point at, or null. Order: the box under the pointer (the smallest, if they
 * nest); else the box holding keyboard focus; else the box nearest the centre line, if any part of
 * it is in the window and it is near enough. `current` is the present choice, which holds on a tie.
 */
export function chooseFocus<T extends FocusCandidate>(candidates: readonly T[], view: FocusView, current: number | null = null): T | null {
  let hovered: T | null = null;
  let focused: T | null = null;
  let best: T | null = null;
  let bestPull: number = FOCUS.minPull;
  for (const c of candidates) {
    if (!c.has) continue;
    const top = c.box.y - view.scrollY;
    const inWindow = top < view.viewH && top + c.box.h > 0 && c.box.x < view.viewW && c.box.x + c.box.w > 0;
    if (!inWindow) continue;
    if (view.pointerOn && view.pointerX >= c.box.x && view.pointerX <= c.box.x + c.box.w && view.pointerY >= top && view.pointerY <= top + c.box.h) {
      if (!hovered || c.box.w * c.box.h < hovered.box.w * hovered.box.h) hovered = c;
    }
    if (c.focused && !focused) focused = c;
    const p = pull(top, c.box.h, view.viewH) + (c.id === current ? FOCUS.sticky : 0);
    if (p > bestPull) {
      best = c;
      bestPull = p;
    }
  }
  return hovered ?? focused ?? best;
}
