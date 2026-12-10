// The exhibit's tilt (docs/design/MOTION.md §7): up to 4° on each axis toward the cursor, with
// `perspective: 1200px`, and the inner panel 12 px nearer than the frame. Guard rail: the tilt
// never moves text more than 3 px. On a wide exhibit 4° would move its far edge more than that,
// so each axis gets the largest angle up to 4° that keeps every point of the inner panel within
// 3 px of where it sits untilted. Pure, so it is tested without a browser.

export const TILT = {
  /** MOTION.md §7: the most either axis turns. */
  maxDeg: 4,
  /** `perspective` on the exhibit, px. */
  perspective: 1200,
  /** How much nearer the inner panel sits than its frame while lifted, px. */
  depth: 12,
  /** The guard rail: no point of the content moves further than this, px. */
  guardPx: 3,
} as const;

const RAD = Math.PI / 180;

/**
 * How far, on screen, the corner of a panel `half` px from the axis moves when it turns by `deg`,
 * against where it sits untilted. The panel sits `depth` px nearer the viewer; `p` is the perspective.
 */
export function shift(half: number, deg: number, depth: number = TILT.depth, p: number = TILT.perspective): number {
  const a = deg * RAD;
  const project = (x: number, z: number) => (x * p) / (p - z);
  const rest = project(half, depth);
  // Turned about the frame's own axis: the point (half, depth) rotates in the x-z plane.
  const x = half * Math.cos(a) - depth * Math.sin(a);
  const z = half * Math.sin(a) + depth * Math.cos(a);
  const near = Math.abs(project(x, z) - rest);
  // The opposite edge turns away from the viewer; the larger of the two is the one that counts.
  const xb = -half * Math.cos(a) - depth * Math.sin(a);
  const zb = -half * Math.sin(a) + depth * Math.cos(a);
  const far = Math.abs(project(xb, zb) - project(-half, depth));
  return Math.max(near, far);
}

/** The largest angle, at most 4°, that keeps a panel `size` px across within the guard rail. */
export function tiltLimit(size: number): number {
  const half = Math.max(0, size) / 2;
  if (shift(half, TILT.maxDeg) <= TILT.guardPx) return TILT.maxDeg;
  let lo = 0;
  let hi: number = TILT.maxDeg;
  for (let i = 0; i < 24; i++) {
    const mid = (lo + hi) / 2;
    if (shift(half, mid) <= TILT.guardPx) lo = mid;
    else hi = mid;
  }
  return lo;
}

/**
 * The turn toward a pointer at (`x`, `y`) inside a box `w` × `h`: rotateY follows the horizontal
 * position and rotateX the vertical, each within its own limit. The panel turns to face the
 * pointer: the edge under it goes back (CSS rotateX > 0 sends the top edge away, rotateY > 0 the
 * right edge), as a card does when you press near its edge.
 */
export function tiltToward(x: number, y: number, w: number, h: number): { rotateX: number; rotateY: number } {
  const nx = w > 0 ? Math.min(1, Math.max(0, x / w)) * 2 - 1 : 0;
  const ny = h > 0 ? Math.min(1, Math.max(0, y / h)) * 2 - 1 : 0;
  // `+ 0` turns a negative zero into zero, so a pointer on the centre reads as no turn at all.
  return { rotateX: -ny * tiltLimit(h) + 0, rotateY: nx * tiltLimit(w) + 0 };
}
