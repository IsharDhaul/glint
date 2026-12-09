// The rail (docs/design/MOTION.md §1 and §4): one star per exhibit in a column at the right edge,
// the current one lit. It answers "where am I" and stays put while the page moves. Pure.

import { clamp } from "@/lib/motion/spring";
import { drawSpikes, type Ctx, type Palette } from "@/components/sky/draw/stars";

export const RAIL = {
  /** From the window's right edge to the column, px. */
  inset: 26,
  /** Between stars, px. */
  gap: 22,
  /** Below this window width there is no margin for it. */
  minWidth: 768,
  /** It needs at least this many exhibits to say anything. */
  minStops: 2,
} as const;

/**
 * Where the reader is along the rail's stops: 0 at the first, `stops - 1` at the last, fractional
 * between. `centres` are the exhibits' centres in page coordinates, top to bottom; `mid` is the
 * page coordinate at the middle of the window.
 */
export function railPosition(centres: readonly number[], mid: number): number {
  const n = centres.length;
  if (n < 2) return 0;
  const first = centres[0]!;
  const last = centres[n - 1]!;
  // Piecewise between neighbours, so stops that are unevenly spaced on the page still light in turn.
  if (mid <= first) return 0;
  if (mid >= last) return n - 1;
  for (let i = 0; i < n - 1; i++) {
    const a = centres[i]!;
    const b = centres[i + 1]!;
    if (mid <= b) return i + (b > a ? (mid - a) / (b - a) : 0);
  }
  return n - 1;
}

/** The stop that is lit. */
export const railCurrent = (position: number, stops: number): number => clamp(Math.round(position), 0, Math.max(0, stops - 1));

/** True when the rail is drawn at all. */
export const railShown = (stops: number, viewW: number): boolean => stops >= RAIL.minStops && viewW >= RAIL.minWidth;

/** Draw the rail: a faint line, a brighter stretch down to the reader's position, a star per stop. */
export function drawRail(ctx: Ctx, stops: number, position: number, viewW: number, viewH: number, dpr: number, fade: number, palette: Palette): void {
  if (!railShown(stops, viewW) || fade <= 0.01) return;
  const x = Math.round((viewW - RAIL.inset) * dpr);
  const y0 = (viewH / 2 - ((stops - 1) * RAIL.gap) / 2) * dpr;
  const gap = RAIL.gap * dpr;
  const current = railCurrent(position, stops);
  ctx.lineWidth = Math.max(1, Math.round(dpr * 0.5));
  ctx.strokeStyle = palette.line;
  ctx.globalAlpha = 0.18 * fade;
  ctx.beginPath();
  ctx.moveTo(x + 0.5, Math.round(y0));
  ctx.lineTo(x + 0.5, Math.round(y0 + (stops - 1) * gap));
  ctx.stroke();
  ctx.globalAlpha = 0.7 * fade;
  ctx.beginPath();
  ctx.moveTo(x + 0.5, Math.round(y0));
  ctx.lineTo(x + 0.5, Math.round(y0 + clamp(position, 0, stops - 1) * gap));
  ctx.stroke();
  for (let i = 0; i < stops; i++) {
    const lit = i === current;
    const passed = i < position;
    const side = Math.max(1, Math.round((lit ? 2.5 : passed ? 2 : 1.5) * dpr));
    const sx = x - (side >> 1);
    const sy = Math.round(y0 + i * gap) - (side >> 1);
    const alpha = (lit ? 1 : passed ? 0.8 : 0.45) * fade;
    ctx.fillStyle = lit ? palette.lit : palette.line;
    ctx.globalAlpha = alpha;
    ctx.fillRect(sx, sy, side, side);
    if (lit) drawSpikes(ctx, sx, sy, side, alpha, dpr);
  }
  ctx.globalAlpha = 1;
}
