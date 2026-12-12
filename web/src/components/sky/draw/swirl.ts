// The galaxy (docs/design/MOTION.md §9a): on the first arrival at /nebula the dust turns once round
// the prompt bar and closes to a ring on its edge, and the star field turns a few degrees with it.
// Pure: positions in, positions out. The engine runs it for `scene`, then lets the dust go.
//
// Every point moves in polar coordinates about the bar's centre:
// - Its radius eases from where it was down to the ring: the bar's edge, pushed a few px out, in the
//   direction the point started in. Never up: a point already inside the ring stays where it is.
// - Its angle turns half a turn with the rest. A box is the same seen from opposite sides, so the
//   edge a point faced when it started is the edge it lands on after half a turn: the ring is where
//   the radius was heading all along.
// - On the way it leans toward the nearer of two spiral arms, and the lean is gone again by the
//   end. That lean, wound by the radius as it shrinks, is what reads as a galaxy and not a drain.
//
// The turn is at most half a turn plus a quarter turn of lean: three quarters, as MOTION.md allows.
//
// The dust's path runs over `slow`, the bar's glide, so the ring closes as the bar lands (MOTION.md
// §9a's feel check: between 300 and 500 ms); it holds there until `scene`, when the engine lets it go.
// The star field turns over the whole `scene`.

import type { Box } from "@/lib/motion/boxes";
import { bezierAt, clamp } from "@/lib/motion/spring";
import { CURVE, DURATION } from "@/lib/motion/tokens";
import type { Dust } from "@/components/sky/draw/dust";

const TAU = Math.PI * 2;

export const SWIRL = {
  /** How long the galaxy lasts, seconds: `scene`. */
  seconds: DURATION.scene / 1000,
  /** The share of it the dust takes to reach the ring: the bar's glide, `slow`, of `scene`. */
  close: DURATION.slow / DURATION.scene,
  /** The bulk turn, in turns. Half, so the ring each point lands on is the edge it started facing. */
  turn: 0.5,
  /** How far a point leans toward its arm mid-flight, as a share of its offset (at most a quarter turn). */
  lean: 0.8,
  /** The arms' winding: radians of turn for each e-fold of radius. */
  wind: 1.1,
  /** Which way it turns: 1 is clockwise on screen. */
  spin: 1 as 1 | -1,
  /** The ring sits this many px outside the bar's edge, plus `ringShare` of a point's own margin. */
  ringMin: 2,
  ringShare: 0.18,
  /** The star field: at most this many degrees of turn about the bar's centre, and this much dolly. */
  fieldTurn: 3,
  fieldDolly: 0.03,
} as const;

/** The turn the field and the dust share, 0 to 1 along the standard curve. */
const eased = (p: number): number => bezierAt(CURVE.standard, clamp(p, 0, 1));

/** Progress through the galaxy, 0 to 1, `elapsed` seconds after it began. A still sky is already at the end. */
export function swirlProgress(elapsed: number, still: boolean): number {
  return still ? 1 : clamp(elapsed / SWIRL.seconds, 0, 1);
}

/** From the centre of a box with half-sizes hw and hh, how far to its edge along the direction (c, s). */
export function edgeDistance(c: number, s: number, hw: number, hh: number): number {
  const ac = Math.abs(c);
  const as = Math.abs(s);
  const tx = ac > 1e-9 ? hw / ac : Number.POSITIVE_INFINITY;
  const ty = as > 1e-9 ? hh / as : Number.POSITIVE_INFINITY;
  return Math.min(tx, ty);
}

/** An angle folded into (-π/2, π/2]: the offset to the nearer of two arms half a turn apart. */
const toNearerArm = (a: number): number => {
  const x = (((a + Math.PI / 2) % Math.PI) + Math.PI) % Math.PI;
  return x - Math.PI / 2;
};

/**
 * Where a point that was at (x0, y0) is at progress `p` (0 to 1), round `box` (window coordinates).
 * `margin` is how far outside the bar's edge its place on the ring is. Writes [x, y] to `out`.
 */
export function swirlPoint(x0: number, y0: number, box: Box, p: number, margin: number, out: [number, number]): void {
  const cx = box.x + box.w / 2;
  const cy = box.y + box.h / 2;
  const dx = x0 - cx;
  const dy = y0 - cy;
  const r0 = Math.hypot(dx, dy);
  if (r0 < 1e-6 || p <= 0) {
    out[0] = x0;
    out[1] = y0;
    return;
  }
  const c = dx / r0;
  const s = dy / r0;
  const ring = edgeDistance(c, s, box.w / 2 + margin, box.h / 2 + margin);
  // Already inside the ring, under the bar or in its margin: it stays. Turning it at its own radius
  // would swing it out past the bar's long sides and back.
  if (r0 <= ring) {
    out[0] = x0;
    out[1] = y0;
    return;
  }
  const t = clamp(p / SWIRL.close, 0, 1);
  const e = eased(t);
  const r = r0 + (ring - r0) * e;
  const a0 = Math.atan2(dy, dx);
  // The arms are wound by the radius: the further out, the further back (they trail the turn).
  const scale = Math.max(1, box.h / 2 + margin);
  const arm = -SWIRL.spin * SWIRL.wind * Math.log(Math.max(r, scale) / scale);
  const lean = SWIRL.lean * Math.sin(Math.PI * t) * toNearerArm(a0 - arm);
  const a = a0 + SWIRL.spin * SWIRL.turn * TAU * e - lean;
  out[0] = cx + r * Math.cos(a);
  out[1] = cy + r * Math.sin(a);
}

/** The place on the ring a point lands, as `swirlPoint` at progress 1. Writes [x, y] to `out`. */
export function ringPoint(x0: number, y0: number, box: Box, margin: number, out: [number, number]): void {
  swirlPoint(x0, y0, box, 1, margin, out);
}

/** How far outside the bar's edge a dust point's place on the ring is, px, from its own margin. */
export const ringMargin = (pointMargin: number): number => SWIRL.ringMin + pointMargin * SWIRL.ringShare;

const at: [number, number] = [0, 0];

/**
 * Move the first `count` points of the dust to progress `p` of the galaxy, from where they were
 * (`fromX`, `fromY`). Their velocity is zero: when the galaxy ends they start from rest.
 */
export function swirlDust(dust: Dust, count: number, fromX: Float32Array, fromY: Float32Array, box: Box, p: number): void {
  for (let i = 0; i < count; i++) {
    swirlPoint(fromX[i]!, fromY[i]!, box, p, ringMargin(dust.margin[i]!), at);
    dust.x[i] = at[0];
    dust.y[i] = at[1];
    dust.vx[i] = 0;
    dust.vy[i] = 0;
  }
}

/** The star field's pose at progress `p`: its turn in radians (signed by the spin) and its dolly. */
export function fieldSwirl(p: number): { turn: number; zoom: number } {
  const e = eased(p);
  return { turn: SWIRL.spin * ((SWIRL.fieldTurn * Math.PI) / 180) * e, zoom: 1 + SWIRL.fieldDolly * e };
}
