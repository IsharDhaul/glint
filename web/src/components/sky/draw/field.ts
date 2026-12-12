// The star field (docs/design/MOTION.md §4): three depths of stars, seeded, so the sky is the same
// on every load. Pure: building the field and placing a star need no DOM.
//
// The field is a tile, wider than the window by a margin on each side and FIELD.tile px tall. A
// layer's position wraps round the tile, so the field never runs out however far the page scrolls,
// and it does not depend on the page's height: a route change or late content never reshuffles it.

import { clamp } from "@/lib/motion/spring";

/** A star's layer: 0 far, 1 mid, 2 near. */
export type Depth = 0 | 1 | 2;

export interface DepthSpec {
  /** Share of the stars in this layer. */
  share: number;
  /** The fraction of page scroll the layer moves by. Content is 1. */
  scroll: number;
  /** The most the layer shifts toward the cursor, px. */
  lean: number;
}

/** MOTION.md §4, back to front. Near stars move most with scroll and least with the cursor. */
export const DEPTHS: readonly [DepthSpec, DepthSpec, DepthSpec] = [
  { share: 0.5, scroll: 0.72, lean: 70 },
  { share: 0.35, scroll: 0.86, lean: 40 },
  { share: 0.15, scroll: 0.98, lean: 14 },
];

/** Photos sit behind the stars: they move least with scroll and lean 40 px. */
export const PHOTO_DEPTH = { scrollMin: 0.55, scrollMax: 0.66, lean: 40 } as const;

export const FIELD = {
  seed: 20261208,
  /** The budget (MOTION.md §11). */
  maxStars: 5200,
  /** One star per this many px² of tile. */
  area: 1900,
  /** Beyond each window edge: more than the far layer's lean plus a route change's 24 px. */
  margin: 112,
  /** Tile height in px, fixed so a resizing window (a phone's address bar) never reshuffles the field. */
  tile: 2400,
  /** Far stars twinkle by this much either way. */
  twinkle: 0.18,
  /** The share of all stars that carry four-point spikes: the brightest, all in the near layer. */
  spiked: 0.02,
  /** Across the whole page the field scales by this much: a slow dolly (MOTION.md §5). */
  dolly: 0.06,
} as const;

/** Star density is a little higher inside each photo, so the photos feel part of the field (MOTION.md §4). */
export const CLUSTER = {
  seed: 5820261,
  /** Extra stars inside one photo. */
  count: 70,
  /** At most this many photos are on a page at once; their stars come out of the 5,200 budget. */
  photos: 5,
  /** How far from the photo's centre they spread, as a fraction of its size (one standard deviation). */
  spread: 0.2,
} as const;

/** A small, fast, seeded generator (mulberry32). The same seed gives the same sky. */
export function seeded(seed: number): () => number {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

/** Which layer a star falls in, from a uniform draw. */
export function depthOf(r: number): Depth {
  return r < DEPTHS[0].share ? 0 : r < DEPTHS[0].share + DEPTHS[1].share ? 1 : 2;
}

/**
 * How far a layer shifts toward the cursor, px. `lean` is the pointer through the follow spring,
 * -0.5 to 0.5: at the window's edge the layer has moved its full `lean`.
 */
export function leanOffset(depth: Depth, lean: number): number {
  return 2 * clamp(lean, -0.5, 0.5) * DEPTHS[depth].lean;
}

/** How far a layer has moved up for a scroll position, px. */
export function scrollOffset(depth: Depth, scroll: number): number {
  return scroll * DEPTHS[depth].scroll;
}

/** a modulo m, always in 0 to m. */
export const wrap = (a: number, m: number): number => ((a % m) + m) % m;

/** The tile's width for a window width. */
export const tileWidth = (viewW: number): number => viewW + 2 * FIELD.margin;

/** How many stars a window of this width shows across its tile, capped at the budget less the photos' own stars. */
export function starCount(viewW: number): number {
  return Math.min(FIELD.maxStars - CLUSTER.count * CLUSTER.photos, Math.max(0, Math.round((tileWidth(viewW) * FIELD.tile) / FIELD.area)));
}

/** The extra stars that sit inside a photo: where each is, as an offset from the photo's centre. */
export interface Cluster {
  readonly n: number;
  /** Offset from the centre, as a fraction of the photo's width and height (roughly normal). */
  readonly gx: Float32Array;
  readonly gy: Float32Array;
  readonly alpha: Float32Array;
  readonly size: Uint8Array;
}

/** Build the photos' stars once: CLUSTER.count for each of CLUSTER.photos layers. Deterministic. */
export function buildCluster(seed: number = CLUSTER.seed, n: number = CLUSTER.count * CLUSTER.photos): Cluster {
  const rnd = seeded(seed);
  // The sum of four uniforms, centred: close enough to a bell, and bounded.
  const bell = () => ((rnd() + rnd() + rnd() + rnd() - 2) / 2) * 2 * CLUSTER.spread;
  const cluster: Cluster = { n, gx: new Float32Array(n), gy: new Float32Array(n), alpha: new Float32Array(n), size: new Uint8Array(n) };
  for (let i = 0; i < n; i++) {
    cluster.gx[i] = bell();
    cluster.gy[i] = bell();
    const mag = Math.pow(rnd(), 3);
    cluster.alpha[i] = 0.4 + mag * 0.55;
    cluster.size[i] = mag > 0.5 ? 2 : 1;
  }
  return cluster;
}

/** How many tints a star or a dust point can take; index into the palette. */
export const TINTS = 4;

export interface Field {
  /** Stars built. The first `starCount(w)` are drawn, so a wider window adds stars and moves none. */
  readonly n: number;
  /** Position in the tile, 0 to 1. */
  readonly u: Float32Array;
  readonly v: Float32Array;
  readonly depth: Uint8Array;
  /** Side of the star's square, in device px: 1 far, 1 to 2 mid and near. */
  readonly size: Uint8Array;
  readonly alpha: Float32Array;
  readonly tint: Uint8Array;
  /** Twinkle: phase in radians and period in seconds (6 to 18). Far stars only. */
  readonly phase: Float32Array;
  readonly period: Float32Array;
  /** 1 on the brightest stars of the near layer. */
  readonly spike: Uint8Array;
}

/** Build the whole field once. Deterministic for a seed. */
export function buildField(seed: number = FIELD.seed, n: number = FIELD.maxStars): Field {
  const rnd = seeded(seed);
  const field: Field = {
    n,
    u: new Float32Array(n),
    v: new Float32Array(n),
    depth: new Uint8Array(n),
    size: new Uint8Array(n),
    alpha: new Float32Array(n),
    tint: new Uint8Array(n),
    phase: new Float32Array(n),
    period: new Float32Array(n),
    spike: new Uint8Array(n),
  };
  // Spiked stars are the brightest of the near layer: this share of the near stars.
  const spikedOfNear = FIELD.spiked / DEPTHS[2].share;
  for (let i = 0; i < n; i++) {
    field.u[i] = rnd();
    field.v[i] = rnd();
    const depth = depthOf(rnd());
    field.depth[i] = depth;
    const bright = rnd();
    // Most stars are faint; a few are bright (a steep magnitude curve, as in the mock).
    const mag = Math.pow(bright, 4.2);
    const spiked = depth === 2 && bright > 1 - spikedOfNear;
    field.spike[i] = spiked ? 1 : 0;
    field.size[i] = depth === 0 ? 1 : spiked || mag > 0.3 ? 2 : 1;
    field.alpha[i] = (0.42 + mag * 0.58) * (depth === 0 ? 0.74 : depth === 1 ? 0.88 : 1);
    const t = rnd();
    field.tint[i] = t < 0.58 ? 0 : t < 0.78 ? 1 : t < 0.92 ? 2 : 3;
    field.phase[i] = rnd() * Math.PI * 2;
    field.period[i] = 6 + rnd() * 12;
  }
  return field;
}

/**
 * A turn and a dolly of the whole field about one point (the arrival at Nebula, MOTION.md §9a):
 * `cos` and `sin` of the angle, worked out once a frame, and the scale.
 */
export interface FieldSpin {
  x: number;
  y: number;
  cos: number;
  sin: number;
  zoom: number;
}

/** Where the sky is this frame: everything a star needs to find its place. */
export interface FieldPose {
  viewW: number;
  viewH: number;
  /** Backing-store px per CSS px. */
  dpr: number;
  /** Scroll position through the scroll spring, px. */
  scroll: number;
  /** The pointer through the follow spring, -0.5 to 0.5. */
  leanX: number;
  leanY: number;
  /** A route change's shift, px (MOTION.md §8). */
  travel: number;
  /** Page progress, 0 to 1: the dolly. */
  progress: number;
  /** Seconds, for the twinkle. Reduced motion passes `twinkle: false`. */
  time: number;
  twinkle: boolean;
  /** 0 to 1: the sky fading in behind the content. */
  fade: number;
  /** The arrival's turn about the bar, while it lasts; absent or null otherwise. */
  spin?: FieldSpin | null;
}

/**
 * A star's place in the window, in CSS px, before snapping. Returns false when it is off screen.
 * Writes [x, y] to `out`. The one formula both the canvas and the tests use.
 */
export function placeStar(field: Field, i: number, pose: FieldPose, out: [number, number]): boolean {
  const depth = field.depth[i] as Depth;
  const w = tileWidth(pose.viewW);
  let x = wrap(field.u[i]! * w + leanOffset(depth, pose.leanX) + pose.travel, w) - FIELD.margin;
  let y = wrap(field.v[i]! * FIELD.tile - scrollOffset(depth, pose.scroll) + leanOffset(depth, pose.leanY), FIELD.tile) - FIELD.margin;
  if (y > pose.viewH + FIELD.margin) return false;
  const zoom = 1 + FIELD.dolly * clamp(pose.progress, 0, 1);
  if (zoom !== 1) {
    x = pose.viewW / 2 + (x - pose.viewW / 2) * zoom;
    y = pose.viewH / 2 + (y - pose.viewH / 2) * zoom;
  }
  const spin = pose.spin;
  if (spin) {
    const dx = x - spin.x;
    const dy = y - spin.y;
    x = spin.x + (dx * spin.cos - dy * spin.sin) * spin.zoom;
    y = spin.y + (dx * spin.sin + dy * spin.cos) * spin.zoom;
  }
  out[0] = x;
  out[1] = y;
  return x > -8 && x < pose.viewW + 8 && y > -8 && y < pose.viewH + 8;
}

/** A star's opacity this frame: its own, times the sky's fade-in, times the far layer's twinkle. */
export function starAlpha(field: Field, i: number, pose: FieldPose): number {
  let a = field.alpha[i]! * pose.fade;
  if (pose.twinkle && field.depth[i] === 0) a *= 1 + FIELD.twinkle * Math.sin((pose.time * Math.PI * 2) / field.period[i]! + field.phase[i]!);
  return a > 1 ? 1 : a;
}
