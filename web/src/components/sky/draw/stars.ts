// Drawing the stars (docs/design/MOTION.md §4). Pure: a context to draw on and numbers to draw.
// Stars are squares snapped to device pixels: no blur and no glow, and only the brightest near
// stars carry spikes.

import { CLUSTER, type Cluster, type Field, type FieldPose, placeStar, seeded, starAlpha, TINTS } from "@/components/sky/draw/field";

/** The part of a 2D canvas context the sky uses. A test passes a recorder with the same shape. */
export interface Ctx {
  fillStyle: string | CanvasGradient | CanvasPattern;
  strokeStyle: string | CanvasGradient | CanvasPattern;
  globalAlpha: number;
  lineWidth: number;
  fillRect(x: number, y: number, w: number, h: number): void;
  clearRect(x: number, y: number, w: number, h: number): void;
  setTransform(a: number, b: number, c: number, d: number, e: number, f: number): void;
  beginPath(): void;
  moveTo(x: number, y: number): void;
  lineTo(x: number, y: number): void;
  stroke(): void;
}

/** Colours, resolved from the theme's tokens when the canvas is built (never per frame). */
export interface Palette {
  /** TINTS colours for stars: mostly ink, a few warmer. */
  stars: readonly string[];
  /** TINTS colours for dust. */
  dust: readonly string[];
  /** Constellation lines and the rail's line (accent-soft). */
  line: string;
  /** The lit rail star, the travelling point, constellation nodes (highlight). */
  lit: string;
}

/** Star indices by tint, so a frame sets fillStyle four times, not once a star. Built once. */
export function byTint(tint: Uint8Array): Uint16Array[] {
  const lists: number[][] = Array.from({ length: TINTS }, () => []);
  for (let i = 0; i < tint.length; i++) lists[tint[i]!]!.push(i);
  return lists.map((l) => Uint16Array.from(l));
}

const at: [number, number] = [0, 0];

/**
 * Draw the first `count` stars of the field at `pose`. The context's transform must be the
 * identity: coordinates are device pixels, rounded. Returns how many stars were on screen.
 */
export function drawStars(ctx: Ctx, field: Field, count: number, pose: FieldPose, palette: Palette, tints: readonly Uint16Array[]): number {
  let drawn = 0;
  const dpr = pose.dpr;
  for (let t = 0; t < tints.length; t++) {
    const list = tints[t]!;
    ctx.fillStyle = palette.stars[t] ?? palette.stars[0]!;
    for (let j = 0; j < list.length; j++) {
      const i = list[j]!;
      if (i >= count) break; // each list is in ascending order
      if (!placeStar(field, i, pose, at)) continue;
      const alpha = starAlpha(field, i, pose);
      if (alpha <= 0.01) continue;
      const x = Math.round(at[0] * dpr);
      const y = Math.round(at[1] * dpr);
      const size = field.size[i]!;
      ctx.globalAlpha = alpha;
      ctx.fillRect(x, y, size, size);
      if (field.spike[i]) drawSpikes(ctx, x, y, size, alpha, dpr);
      drawn++;
    }
  }
  ctx.globalAlpha = 1;
  return drawn;
}

/**
 * The extra stars inside one photo (MOTION.md §4). They ride with the photo: `left`, `top`, `width`
 * and `height` are where its layer is this frame, and `strength` (0 to 1) is how much of the photo
 * is showing, so they come and go with it. `centreY` is where in the layer's height they gather.
 * Identity transform, device pixels. Returns how many were drawn.
 */
export function drawCluster(ctx: Ctx, cluster: Cluster, layer: number, left: number, top: number, width: number, height: number, centreY: number, strength: number, viewW: number, viewH: number, dpr: number, palette: Palette): number {
  if (strength <= 0.01) return 0;
  const from = (layer % CLUSTER.photos) * CLUSTER.count;
  const to = Math.min(cluster.n, from + CLUSTER.count);
  let drawn = 0;
  ctx.fillStyle = palette.stars[0]!;
  for (let i = from; i < to; i++) {
    const x = left + width * (0.5 + cluster.gx[i]!);
    const y = top + height * (centreY + cluster.gy[i]!);
    if (x < 0 || x > viewW || y < 0 || y > viewH) continue;
    const size = cluster.size[i]!;
    ctx.globalAlpha = Math.min(1, cluster.alpha[i]! * strength);
    ctx.fillRect(Math.round(x * dpr), Math.round(y * dpr), size, size);
    drawn++;
  }
  ctx.globalAlpha = 1;
  return drawn;
}

/** Four one-pixel arms from a star's core, fading outward. The context keeps its fillStyle. */
export function drawSpikes(ctx: Ctx, x: number, y: number, size: number, alpha: number, dpr: number): void {
  const inner = Math.max(2, Math.round(2 * dpr));
  const outer = Math.max(2, Math.round(2.5 * dpr));
  const mid = Math.floor(size / 2);
  for (let pass = 0; pass < 2; pass++) {
    const from = pass === 0 ? 0 : inner;
    const len = pass === 0 ? inner : outer;
    ctx.globalAlpha = alpha * (pass === 0 ? 0.6 : 0.28);
    ctx.fillRect(x - from - len, y + mid, len, 1);
    ctx.fillRect(x + size + from, y + mid, len, 1);
    ctx.fillRect(x + mid, y - from - len, 1, len);
    ctx.fillRect(x + mid, y + size + from, 1, len);
  }
}

/** One shooting star: where it starts, how it moves, how long it lives. CSS px and seconds. */
export interface ShootingStar {
  x: number;
  y: number;
  vx: number;
  vy: number;
  born: number;
  life: number;
  /** Tail length, px. */
  len: number;
}

/** One shooting star every 15 to 25 s (MOTION.md §3). How long one lives, how fast and how long its tail: from the mock. */
export const SHOOTING = { minGap: 15, maxGap: 25, minLife: 1.4, maxLife: 2, minSpeed: 420, maxSpeed: 680, minTail: 180, maxTail: 340 } as const;

export interface ShootingStars {
  rnd: () => number;
  /** When the next one starts, seconds. */
  next: number;
  live: ShootingStar | null;
}

export function createShootingStars(seed: number): ShootingStars {
  const rnd = seeded(seed);
  return { rnd, next: SHOOTING.minGap + rnd() * (SHOOTING.maxGap - SHOOTING.minGap), live: null };
}

/** Start one when it is due, retire it when its life is over. Pure apart from mutating `s`. */
export function stepShootingStars(s: ShootingStars, time: number, viewW: number, viewH: number): void {
  if (s.live && time - s.live.born >= s.live.life) s.live = null;
  if (s.live || time < s.next) return;
  const { rnd } = s;
  const fromLeft = rnd() > 0.5;
  const angle = 0.35 + rnd() * 0.5;
  const speed = SHOOTING.minSpeed + rnd() * (SHOOTING.maxSpeed - SHOOTING.minSpeed);
  s.live = {
    x: fromLeft ? rnd() * viewW * 0.5 : viewW * 0.5 + rnd() * viewW * 0.5,
    y: rnd() * viewH * 0.45,
    vx: Math.cos(angle) * speed * (fromLeft ? 1 : -1),
    vy: Math.sin(angle) * speed,
    born: time,
    life: SHOOTING.minLife + rnd() * (SHOOTING.maxLife - SHOOTING.minLife),
    len: SHOOTING.minTail + rnd() * (SHOOTING.maxTail - SHOOTING.minTail),
  };
  s.next = time + SHOOTING.minGap + rnd() * (SHOOTING.maxGap - SHOOTING.minGap);
}

/** A thin line that brightens and fades over its life (no faster than MOTION.md §12 allows). */
export function drawShootingStar(ctx: Ctx, star: ShootingStar, time: number, dpr: number, fade: number, palette: Palette): void {
  const k = (time - star.born) / star.life;
  if (k < 0 || k >= 1) return;
  const glow = Math.sin(k * Math.PI) * fade;
  const speed = Math.hypot(star.vx, star.vy);
  const hx = (star.x + star.vx * (time - star.born)) * dpr;
  const hy = (star.y + star.vy * (time - star.born)) * dpr;
  const ux = (-star.vx / speed) * star.len * dpr;
  const uy = (-star.vy / speed) * star.len * dpr;
  ctx.strokeStyle = palette.stars[1] ?? palette.stars[0]!;
  ctx.lineWidth = Math.max(1, Math.round(dpr * 0.75));
  // Three stretches of tail, each fainter than the one before it.
  const cuts = [0, 0.18, 0.5, 1];
  const alphas = [0.85, 0.4, 0.14];
  for (let i = 0; i < 3; i++) {
    ctx.globalAlpha = glow * alphas[i]!;
    ctx.beginPath();
    ctx.moveTo(hx + ux * cuts[i]!, hy + uy * cuts[i]!);
    ctx.lineTo(hx + ux * cuts[i + 1]!, hy + uy * cuts[i + 1]!);
    ctx.stroke();
  }
  ctx.globalAlpha = 1;
}
