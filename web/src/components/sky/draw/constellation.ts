// The constellation (docs/design/MOTION.md §4): eight points round the box the sky is pointing
// at, joined in order over 3.2 s. It never crosses the box, and it is drawn at 30% opacity.
// Also here: the one bright point that travels a box's border while Nebula streams (§9). Pure.

import type { Box } from "@/lib/motion/boxes";
import { clamp } from "@/lib/motion/spring";
import { AMBIENT, DURATION } from "@/lib/motion/tokens";
import { edgePoint } from "@/components/sky/draw/dust";
import type { Ctx, Palette } from "@/components/sky/draw/stars";

export const CONSTELLATION = {
  points: 8,
  /** Line opacity (MOTION.md §4). */
  opacity: 0.3,
  /** Seconds to draw all eight lines. */
  draw: AMBIENT.constellationDraw / 1000,
  /** Seconds after the box becomes active before the first line starts: `base`. */
  delay: DURATION.base / 1000,
  /** Seconds for the one just left to fade: `slow`. */
  fadeOut: DURATION.slow / 1000,
  /** Seconds for the new one to fade in: `slow`. */
  fadeIn: DURATION.slow / 1000,
} as const;

const hash = (j: number, id: number, s: number): number => {
  let n = (Math.imul(j, 374761393) + Math.imul(id, 668265263) + Math.imul(s, 982451653)) | 0;
  n = Math.imul(n ^ (n >>> 13), 1274126177);
  return ((n ^ (n >>> 16)) >>> 0) / 4294967296;
};

/**
 * Eight points round a box, clockwise from outside its top-left corner: a corner, a point off the
 * middle of an edge, the next corner, and so on. Every point is outside the box, and each line
 * between neighbours stays on one side of it, so nothing crosses the box. `id` varies the shape
 * from one box to the next; the same id and box give the same points. Writes 16 numbers to `out`.
 */
export function constellationPoints(box: Box, id: number, out: number[] = []): number[] {
  const corner = (j: number) => 8 + 16 * hash(j, id, 5);
  const off = (j: number) => 12 + 26 * hash(j, id, 5);
  const along = (j: number) => 0.22 + 0.56 * hash(j + 20, id, 5);
  const { x, y, w, h } = box;
  out[0] = x - corner(0);
  out[1] = y - corner(1);
  out[2] = x + w * along(0);
  out[3] = y - off(2);
  out[4] = x + w + corner(3);
  out[5] = y - corner(4);
  out[6] = x + w + off(5);
  out[7] = y + h * along(1);
  out[8] = x + w + corner(6);
  out[9] = y + h + corner(7);
  out[10] = x + w * along(2);
  out[11] = y + h + off(8);
  out[12] = x - corner(9);
  out[13] = y + h + corner(10);
  out[14] = x - off(11);
  out[15] = y + h * along(3);
  return out;
}

/** True when the point is inside the box or on its edge. */
export function insideBox(px: number, py: number, box: Box): boolean {
  return px >= box.x && px <= box.x + box.w && py >= box.y && py <= box.y + box.h;
}

/** True when the segment a to b passes through the box (touching the edge counts). */
export function segmentCrossesBox(ax: number, ay: number, bx: number, by: number, box: Box): boolean {
  // Liang-Barsky clipping of the segment against the box.
  let t0 = 0;
  let t1 = 1;
  const dx = bx - ax;
  const dy = by - ay;
  const edges: [number, number][] = [
    [-dx, ax - box.x],
    [dx, box.x + box.w - ax],
    [-dy, ay - box.y],
    [dy, box.y + box.h - ay],
  ];
  for (const [p, q] of edges) {
    if (p === 0) {
      if (q < 0) return false;
      continue;
    }
    const t = q / p;
    if (p < 0) {
      if (t > t1) return false;
      if (t > t0) t0 = t;
    } else {
      if (t < t0) return false;
      if (t < t1) t1 = t;
    }
  }
  return t0 <= t1;
}

/** How much of the drawing is done, 0 to 1, `since` seconds after the box became active. */
export function drawProgress(since: number): number {
  const x = clamp((since - CONSTELLATION.delay) / CONSTELLATION.draw, 0, 1);
  return 1 - Math.pow(1 - x, 3);
}

/**
 * Draw a constellation: `progress` of its eight lines (0 to 1, in order, the last one closing the
 * loop) and the points reached so far, at `fade` (0 to 1). `points` are in window coordinates, CSS
 * px; the context's transform is the identity.
 */
export function drawConstellation(ctx: Ctx, points: readonly number[], progress: number, fade: number, dpr: number, palette: Palette): void {
  if (fade <= 0.01 || progress <= 0) return;
  const n = CONSTELLATION.points;
  const reach = clamp(progress, 0, 1) * n;
  ctx.strokeStyle = palette.line;
  ctx.lineWidth = Math.max(1, Math.round(dpr * 0.5));
  ctx.globalAlpha = CONSTELLATION.opacity * fade;
  ctx.beginPath();
  for (let j = 0; j < n; j++) {
    const part = clamp(reach - j, 0, 1);
    if (part <= 0) break;
    const ax = points[j * 2]! * dpr;
    const ay = points[j * 2 + 1]! * dpr;
    const k = ((j + 1) % n) * 2;
    ctx.moveTo(Math.round(ax) + 0.5, Math.round(ay) + 0.5);
    ctx.lineTo(Math.round(ax + (points[k]! * dpr - ax) * part) + 0.5, Math.round(ay + (points[k + 1]! * dpr - ay) * part) + 0.5);
  }
  ctx.stroke();
  // The points themselves: small squares, each arriving as its line sets off.
  ctx.fillStyle = palette.lit;
  const side = Math.max(2, Math.round(dpr * 1.5));
  for (let j = 0; j < n; j++) {
    const arrived = clamp(reach - j + 0.3, 0, 1);
    if (arrived <= 0) continue;
    ctx.globalAlpha = fade * arrived * 0.9;
    ctx.fillRect(Math.round(points[j * 2]! * dpr) - (side >> 1), Math.round(points[j * 2 + 1]! * dpr) - (side >> 1), side, side);
  }
  ctx.globalAlpha = 1;
}

/** Seconds for the bright point to lap a box's border while Nebula streams (MOTION.md §9). */
export const LAP_SECONDS = 12;

const lap: [number, number] = [0, 0];

/** Where the travelling point is, `since` seconds into streaming. Writes [x, y] to `out`. */
export function lapPoint(box: Box, since: number, out: [number, number]): void {
  edgePoint(box, since / LAP_SECONDS, 0, out);
}

/** One bright point on the box's border with a short fading tail behind it. */
export function drawLapPoint(ctx: Ctx, box: Box, since: number, fade: number, dpr: number, palette: Palette): void {
  if (fade <= 0.01) return;
  ctx.fillStyle = palette.lit;
  const side = Math.max(2, Math.round(dpr * 2));
  for (let i = 0; i < 6; i++) {
    lapPoint(box, since - i * 0.05, lap);
    ctx.globalAlpha = fade * (i === 0 ? 1 : 0.5 * (1 - i / 6));
    const s = i === 0 ? side : Math.max(1, side - 1);
    ctx.fillRect(Math.round(lap[0] * dpr) - (s >> 1), Math.round(lap[1] * dpr) - (s >> 1), s, s);
  }
  ctx.globalAlpha = 1;
}
