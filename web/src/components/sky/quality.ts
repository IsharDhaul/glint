// The slow-device step-down (docs/design/MOTION.md §11): 20 frames in a row over 24 ms halve the
// dust; again, pointer follow stops; again, the sky stands still. Also the frame-cost bookkeeping
// and the canvas ratio the budgets ask for. Pure.

export const QUALITY = {
  /** A frame longer than this, in ms, is slow. */
  slowMs: 24,
  /** This many slow frames in a row step the sky down once. */
  run: 20,
  /** A gap longer than this is a pause (a hidden tab, a debugger), not a slow frame. */
  pauseMs: 250,
} as const;

/** 0 full; 1 half the dust; 2 no pointer follow either; 3 a still sky. */
export type QualityLevel = 0 | 1 | 2 | 3;

export interface Quality {
  level: QualityLevel;
  /** Slow frames in a row so far. */
  slow: number;
}

export const createQuality = (): Quality => ({ level: 0, slow: 0 });

/**
 * Count one frame. `frameMs` is the time since the previous frame. Returns true when the level
 * just changed. The level only goes down: a device that was slow once is not asked again.
 */
export function stepQuality(q: Quality, frameMs: number): boolean {
  if (q.level >= 3 || frameMs > QUALITY.pauseMs || frameMs <= QUALITY.slowMs) {
    q.slow = 0;
    return false;
  }
  if (++q.slow < QUALITY.run) return false;
  q.slow = 0;
  q.level = (q.level + 1) as QualityLevel;
  return true;
}

/** The share of the dust drawn at a level. */
export const dustShare = (level: QualityLevel): number => (level >= 1 ? 0.5 : 1);
/** Whether the sky still leans to the pointer at a level. */
export const followsPointer = (level: QualityLevel): boolean => level < 2;
/** Whether the sky has stopped moving at a level. */
export const standsStill = (level: QualityLevel): boolean => level >= 3;

/**
 * True when a WebGL renderer name says the browser draws in software (no GPU acceleration:
 * a headless browser, a virtual machine, hardware acceleration switched off). There, every frame
 * of a full-window animation is composited on the CPU, so the sky starts where a slow device ends
 * up: still. An unknown or masked name is taken as hardware.
 */
export function isSoftwareRenderer(name: string | null | undefined): boolean {
  return /swiftshader|llvmpipe|softpipe|software|basic render/i.test(name ?? "");
}

/** Frame-cost bookkeeping for the budgets: how long the sky's own work took. */
export interface FrameStats {
  frames: number;
  /** Total ms of sky work. */
  sum: number;
  /** The worst single frame, ms. */
  max: number;
  /** The last frame, ms. */
  last: number;
}

export const createStats = (): FrameStats => ({ frames: 0, sum: 0, max: 0, last: 0 });

export function recordFrame(stats: FrameStats, ms: number): void {
  stats.frames++;
  stats.sum += ms;
  stats.last = ms;
  if (ms > stats.max) stats.max = ms;
}

/** The budget for the canvas's backing store (MOTION.md §11). */
export const MAX_CANVAS_PIXELS = 4.6e6;

/**
 * The canvas's backing-store ratio: the device's, capped at 2, lowered until the canvas fits the
 * pixel budget ("lower the ratio before the count"). A lowered ratio gives a whole number of
 * pixels across, so the canvas never rounds up past the budget (see canvasSize).
 */
export function canvasRatio(viewW: number, viewH: number, devicePixelRatio: number, maxPixels: number = MAX_CANVAS_PIXELS): number {
  const ratio = Math.min(2, Math.max(1, devicePixelRatio || 1));
  if (viewW <= 0 || viewH <= 0 || viewW * viewH * ratio * ratio <= maxPixels) return ratio;
  const across = Math.floor(Math.sqrt(maxPixels / (viewW * viewH)) * viewW);
  return Math.max(0.5, across / viewW);
}

/** The backing store for a CSS size at a ratio: [width, height] in whole pixels, never over what the ratio allows. */
export function canvasSize(viewW: number, viewH: number, ratio: number): [number, number] {
  return [Math.round(viewW * ratio), Math.floor(viewH * ratio)];
}
