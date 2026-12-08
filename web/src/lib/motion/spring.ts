// Pure motion maths (docs/design/MOTION.md §10): the spring step the sky's loop uses for anything a
// hand drives, a low-pass filter for scroll velocity, and the curve evaluator for anything the app
// drives. No DOM, no time source: the caller passes dt.

import type { Bezier, SpringToken } from "@/lib/motion/tokens";

export const clamp = (v: number, lo: number, hi: number): number => (v < lo ? lo : v > hi ? hi : v);

export const lerp = (a: number, b: number, t: number): number => a + (b - a) * t;

/** A value on a spring: where it is and how fast it is moving. Mutated in place by stepSpring. */
export interface SpringState {
  x: number;
  v: number;
}

/** Longest slice the integrator takes at once: stiff springs stay stable on a slow frame. */
const MAX_SLICE = 1 / 240;
/** A frame longer than this is a pause (hidden tab, breakpoint), not motion to catch up on. */
export const MAX_DT = 0.1;

/**
 * Advance a spring toward `target` by `dt` seconds (semi-implicit Euler in slices of at most
 * 1/240 s, so 60 Hz and 120 Hz displays land on the same curve). Snaps to rest once it is within
 * `rest` of the target and nearly still, so a settled value stops changing and stops writing.
 * Returns true while the spring is still moving.
 */
export function stepSpring(s: SpringState, target: number, k: SpringToken, dt: number, rest = 0.001): boolean {
  let left = clamp(dt, 0, MAX_DT);
  while (left > 0) {
    const h = left > MAX_SLICE ? MAX_SLICE : left;
    const a = (-k.stiffness * (s.x - target) - k.damping * s.v) / k.mass;
    s.v += a * h;
    s.x += s.v * h;
    left -= h;
  }
  if (Math.abs(s.x - target) < rest && Math.abs(s.v) < rest * 10) {
    s.x = target;
    s.v = 0;
    return false;
  }
  return true;
}

/** Put a spring at its target with no motion (reduced motion, a resize, the first frame). */
export function settleSpring(s: SpringState, target: number): void {
  s.x = target;
  s.v = 0;
}

/**
 * One step of a first-order low-pass: `prev` moves toward `raw` with time constant `tau` seconds.
 * Frame-rate independent (the blend comes from dt, not from a per-frame constant).
 */
export function lowPass(prev: number, raw: number, dt: number, tau: number): number {
  if (dt <= 0) return prev;
  return prev + (raw - prev) * (1 - Math.exp(-dt / tau));
}

/** y at x on a CSS cubic-bezier (x in 0 to 1). Newton's method, then bisection if it stalls. */
export function bezierAt([x1, y1, x2, y2]: Bezier, x: number): number {
  if (x <= 0) return 0;
  if (x >= 1) return 1;
  const cx = 3 * x1;
  const bx = 3 * (x2 - x1) - cx;
  const ax = 1 - cx - bx;
  const cy = 3 * y1;
  const by = 3 * (y2 - y1) - cy;
  const ay = 1 - cy - by;
  const sx = (t: number) => ((ax * t + bx) * t + cx) * t;
  const dx = (t: number) => (3 * ax * t + 2 * bx) * t + cx;
  let t = x;
  for (let i = 0; i < 8; i++) {
    const err = sx(t) - x;
    if (Math.abs(err) < 1e-6) return ((ay * t + by) * t + cy) * t;
    const d = dx(t);
    if (Math.abs(d) < 1e-6) break;
    t -= err / d;
  }
  let lo = 0;
  let hi = 1;
  t = x;
  for (let i = 0; i < 32; i++) {
    const err = sx(t) - x;
    if (Math.abs(err) < 1e-6) break;
    if (err > 0) hi = t;
    else lo = t;
    t = (lo + hi) / 2;
  }
  return ((ay * t + by) * t + cy) * t;
}

/** A value moved by the app along a curve: from `from` to `to`, starting at `at`, over `ms`. */
export interface Tween {
  from: number;
  to: number;
  /** seconds on the caller's clock */
  at: number;
  /** seconds */
  dur: number;
}

/** Where a tween is at time `t` (seconds), along `curve`. Before it starts: `from`; after: `to`. */
export function tweenAt(tw: Tween, curve: Bezier, t: number): number {
  if (tw.dur <= 0) return tw.to;
  return lerp(tw.from, tw.to, bezierAt(curve, clamp((t - tw.at) / tw.dur, 0, 1)));
}
