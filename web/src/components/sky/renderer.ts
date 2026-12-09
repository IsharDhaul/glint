// The seam between the sky's loop and what paints it (docs/design/MOTION.md §10, option D): the
// engine talks to a SkyRenderer, so the 2D canvas can be swapped for WebGL later without touching
// the loop. Today there is one renderer.

import type { Ctx } from "@/components/sky/draw/stars";
import { runFrame, type Scene, type Sinks } from "@/components/sky/frame";
import { canvasSize } from "@/components/sky/quality";

export interface SkyRenderer {
  /** Give the surface its backing size: CSS size times `ratio`, in whole pixels (canvasSize). */
  resize(width: number, height: number, ratio: number): void;
  /** Step and paint one frame (see runFrame). Returns false when only the ambient drift is left. */
  frame(scene: Scene, now: number, sinks: Sinks, gapMs?: number): boolean;
}

/** One 2D canvas. Null when the browser gives no 2D context. */
export function createCanvasRenderer(canvas: HTMLCanvasElement): SkyRenderer | null {
  const ctx = canvas.getContext("2d") as Ctx | null;
  if (!ctx) return null;
  return {
    resize(width, height, ratio) {
      const [w, h] = canvasSize(width, height, ratio);
      if (canvas.width !== w) canvas.width = w;
      if (canvas.height !== h) canvas.height = h;
    },
    frame: (scene, now, sinks, gapMs) => runFrame(scene, ctx, now, sinks, gapMs),
  };
}
