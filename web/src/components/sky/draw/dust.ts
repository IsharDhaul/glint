// Dust (docs/design/MOTION.md §4 and §6): up to 1,100 points that drift on a slow current, follow
// the cursor when it is near, trail behind the page when it scrolls, and gather, a third of them,
// on the edge of whatever the sky is pointing at. Pure: typed arrays in, typed arrays out.

import type { Box } from "@/lib/motion/boxes";
import { clamp } from "@/lib/motion/spring";
import { seeded, TINTS } from "@/components/sky/draw/field";
import type { Ctx, Palette } from "@/components/sky/draw/stars";

export const DUST = {
  seed: 8122026,
  /** The budget (MOTION.md §11). */
  max: 1100,
  /** One point per this many px² of window. */
  area: 1500,
  /** Dust within this many px of the cursor drifts after it. */
  reach: 320,
  /** ...at up to this many px a frame (a 60 Hz frame; scaled by dt). */
  maxSpeed: 6,
  /** The longest a point stretches with scroll velocity, px. */
  stretch: 14,
  /** The share that gathers on the active box's edge. */
  gather: 1 / 3,
  /** Laps of the box's edge per second while gathered: slow enough to read as drift. */
  orbit: 0.014,
} as const;

export interface Dust {
  readonly n: number;
  /** Where a point starts, as fractions of the window. */
  readonly fx: Float32Array;
  readonly fy: Float32Array;
  /** Position and velocity in the window, CSS px (velocity per 60 Hz frame). */
  readonly x: Float32Array;
  readonly y: Float32Array;
  readonly vx: Float32Array;
  readonly vy: Float32Array;
  /** Where on a box's edge it gathers (0 to 1 round the perimeter) and how far outside it, px. */
  readonly u: Float32Array;
  readonly margin: Float32Array;
  /** Rank, 0 to 1: points under DUST.gather go to the active box. */
  readonly rank: Float32Array;
  /** Side of its square in device px, and opacity. */
  readonly size: Uint8Array;
  readonly alpha: Float32Array;
  /** Wobble phase, how much it moves with scroll, how hard it is pulled to the edge. */
  readonly phase: Float32Array;
  readonly parallax: Float32Array;
  readonly pull: Float32Array;
  /** 0 to 1: how gathered it is, for a little extra brightness on the edge. */
  readonly gathered: Float32Array;
  /** Which way it circles a box: 1 or -1. */
  readonly spin: Int8Array;
  readonly tint: Uint8Array;
}

/** Build the dust once. Deterministic for a seed. */
export function buildDust(seed: number = DUST.seed, n: number = DUST.max): Dust {
  const rnd = seeded(seed);
  const dust: Dust = {
    n,
    fx: new Float32Array(n),
    fy: new Float32Array(n),
    x: new Float32Array(n),
    y: new Float32Array(n),
    vx: new Float32Array(n),
    vy: new Float32Array(n),
    u: new Float32Array(n),
    margin: new Float32Array(n),
    rank: new Float32Array(n),
    size: new Uint8Array(n),
    alpha: new Float32Array(n),
    phase: new Float32Array(n),
    parallax: new Float32Array(n),
    pull: new Float32Array(n),
    gathered: new Float32Array(n),
    spin: new Int8Array(n),
    tint: new Uint8Array(n),
  };
  for (let i = 0; i < n; i++) {
    dust.fx[i] = rnd();
    dust.fy[i] = rnd();
    dust.u[i] = rnd();
    dust.rank[i] = rnd();
    dust.margin[i] = 3 + Math.pow(rnd(), 1.7) * 40;
    dust.size[i] = rnd() < 0.3 ? 2 : 1;
    dust.alpha[i] = 0.2 + rnd() * 0.42;
    dust.tint[i] = Math.min(TINTS - 1, Math.floor(rnd() * TINTS));
    dust.phase[i] = rnd() * Math.PI * 2;
    dust.spin[i] = rnd() > 0.5 ? 1 : -1;
    dust.parallax[i] = 0.45 + rnd() * 0.5;
    dust.pull[i] = 0.012 + rnd() * 0.02;
  }
  return dust;
}

/** How many points a window shows. `share` halves it on a slow device (MOTION.md §11). */
export function dustCount(viewW: number, viewH: number, share = 1): number {
  return Math.floor(Math.min(DUST.max, Math.max(0, Math.round((viewW * viewH) / DUST.area))) * share);
}

/** Put every point back where the seed says it starts, at rest. */
export function placeDust(dust: Dust, viewW: number, viewH: number): void {
  for (let i = 0; i < dust.n; i++) {
    dust.x[i] = dust.fx[i]! * viewW;
    dust.y[i] = dust.fy[i]! * viewH;
    dust.vx[i] = 0;
    dust.vy[i] = 0;
    dust.gathered[i] = 0;
  }
}

/**
 * The point `u` of the way round a box's edge (clockwise from its top-left corner), pushed
 * `margin` px outside it. Writes [x, y] to `out`.
 */
export function edgePoint(box: Box, u: number, margin: number, out: [number, number]): void {
  const w = box.w + 2 * margin;
  const h = box.h + 2 * margin;
  let d = (((u % 1) + 1) % 1) * 2 * (w + h);
  const x0 = box.x - margin;
  const y0 = box.y - margin;
  if (d < w) {
    out[0] = x0 + d;
    out[1] = y0;
    return;
  }
  d -= w;
  if (d < h) {
    out[0] = x0 + w;
    out[1] = y0 + d;
    return;
  }
  d -= h;
  if (d < w) {
    out[0] = x0 + w - d;
    out[1] = y0 + h;
    return;
  }
  d -= w;
  out[0] = x0;
  out[1] = y0 + h - d;
}

const hash = (x: number, y: number, s: number): number => {
  let n = (Math.imul(x, 374761393) + Math.imul(y, 668265263) + Math.imul(s, 982451653)) | 0;
  n = Math.imul(n ^ (n >>> 13), 1274126177);
  return ((n ^ (n >>> 16)) >>> 0) / 4294967296;
};

/** Smooth value noise, 0 to 1: the slow current the free dust drifts on. */
export function noise(x: number, y: number, s: number): number {
  const xi = Math.floor(x);
  const yi = Math.floor(y);
  const xf = x - xi;
  const yf = y - yi;
  const u = xf * xf * (3 - 2 * xf);
  const v = yf * yf * (3 - 2 * yf);
  const a = hash(xi, yi, s);
  const b = hash(xi + 1, yi, s);
  const c = hash(xi, yi + 1, s);
  const d = hash(xi + 1, yi + 1, s);
  return a + (b - a) * u + (c - a) * v + (a - b - c + d) * u * v;
}

/** What the dust needs to know about this frame. Window coordinates, CSS px. */
export interface DustEnv {
  viewW: number;
  viewH: number;
  /** Seconds since the last step. */
  dt: number;
  time: number;
  /** How far the page scrolled this frame, px (down is positive). */
  scrolled: number;
  pointerX: number;
  pointerY: number;
  /** A pointer is in the window and the sky is following it. */
  pointerOn: boolean;
  /** The box the sky points at, in window coordinates, or null. */
  target: Box | null;
  /** 0 to 1: how far the dust has tightened onto the target's edge (Nebula at work, MOTION.md §9). */
  tight: number;
  /** Laps round the target's edge so far: the caller integrates it, so a change of speed never jumps. */
  orbit: number;
}

const edge: [number, number] = [0, 0];
const TAU = Math.PI * 2;

/** Advance the first `count` points by one frame. */
export function stepDust(dust: Dust, count: number, env: DustEnv): void {
  // The mock's constants are per 60 Hz frame; f scales them to the frame that actually passed.
  const f = clamp(env.dt * 60, 0, 3);
  if (f <= 0) return;
  const { target } = env;
  const dampGathered = Math.pow(0.9, f);
  const dampFree = Math.pow(0.97, f);
  const settle = 1 - Math.pow(0.95, f);
  const drag = clamp(env.scrolled, -90, 90) * 0.5;
  const wobble = 6 * (1 - 0.7 * env.tight);
  const reach2 = DUST.reach * DUST.reach;
  for (let i = 0; i < count; i++) {
    let x = dust.x[i]!;
    let y = dust.y[i]!;
    let vx = dust.vx[i]!;
    let vy = dust.vy[i]!;
    const gathering = target !== null && dust.rank[i]! < DUST.gather;
    if (gathering) {
      // Tightening pulls the point's own margin in toward the edge.
      const margin = dust.margin[i]! * (1 - 0.82 * env.tight) + 2 * env.tight;
      edgePoint(target, dust.u[i]! + env.orbit * dust.spin[i]!, margin, edge);
      const dx = edge[0] + Math.sin(env.time * 0.7 + dust.phase[i]!) * wobble - x;
      const dy = edge[1] + Math.cos(env.time * 0.6 + dust.phase[i]!) * wobble - y;
      const pull = dust.pull[i]! * 0.22 * (1 + env.tight) * f;
      vx = (vx + dx * pull) * dampGathered;
      vy = (vy + dy * pull) * dampGathered;
      dust.gathered[i] = dust.gathered[i]! + (1 - dust.gathered[i]!) * settle;
    } else {
      const a = noise(x * 0.004, y * 0.004 + env.time * 0.03, 9) * TAU * 2;
      vx = (vx + Math.cos(a) * 0.012 * f) * dampFree;
      vy = (vy + Math.sin(a) * 0.012 * f) * dampFree;
      dust.gathered[i] = dust.gathered[i]! * (1 - settle);
    }
    if (env.pointerOn) {
      // Dust near the cursor drifts after it. No swirl, no repulsion.
      const dx = env.pointerX - x;
      const dy = env.pointerY - y;
      const d2 = dx * dx + dy * dy;
      if (d2 < reach2 && d2 > 1600) {
        const d = Math.sqrt(d2);
        const k = (1 - d / DUST.reach) * 0.05 * f;
        vx += (dx / d) * k;
        vy += (dy / d) * k;
      }
    }
    const speed2 = vx * vx + vy * vy;
    if (speed2 > DUST.maxSpeed * DUST.maxSpeed) {
      const k = DUST.maxSpeed / Math.sqrt(speed2);
      vx *= k;
      vy *= k;
    }
    x += vx * f;
    y += vy * f - drag * dust.parallax[i]!;
    if (!gathering) {
      // Free dust that leaves one side returns on the other.
      if (x < -30 || x > env.viewW + 30) x = ((((x + 30) % (env.viewW + 60)) + env.viewW + 60) % (env.viewW + 60)) - 30;
      if (y < -30 || y > env.viewH + 30) y = ((((y + 30) % (env.viewH + 60)) + env.viewH + 60) % (env.viewH + 60)) - 30;
    }
    dust.x[i] = x;
    dust.y[i] = y;
    dust.vx[i] = vx;
    dust.vy[i] = vy;
  }
}

/**
 * Draw the first `count` points. Identity transform, device pixels. `velocity` is the smoothed
 * scroll velocity in px per second: a point stretches along it, up to DUST.stretch px.
 */
export function drawDust(ctx: Ctx, dust: Dust, count: number, dpr: number, velocity: number, fade: number, palette: Palette, tints: readonly Uint16Array[]): void {
  const stretch = (clamp(Math.abs(velocity), 0, 1200) / 1200) * DUST.stretch * dpr;
  for (let t = 0; t < tints.length; t++) {
    const list = tints[t]!;
    ctx.fillStyle = palette.dust[t] ?? palette.dust[0]!;
    for (let j = 0; j < list.length; j++) {
      const i = list[j]!;
      if (i >= count) break;
      const alpha = Math.min(0.95, dust.alpha[i]! * (1 + dust.gathered[i]! * 0.8)) * fade;
      if (alpha <= 0.01) continue;
      const size = dust.size[i]!;
      const x = Math.round(dust.x[i]! * dpr);
      const y = Math.round(dust.y[i]! * dpr);
      const len = Math.round(stretch * dust.parallax[i]!);
      ctx.globalAlpha = alpha;
      // Scrolling down moves the page up, so the tail hangs below the point; scrolling up, above it.
      if (len > size) ctx.fillRect(x, velocity > 0 ? y : y - len + size, size, len);
      else ctx.fillRect(x, y, size, size);
    }
  }
  ctx.globalAlpha = 1;
}
