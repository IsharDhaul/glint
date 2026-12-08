// Test helpers for the sky's pure code: a canvas context that records what was drawn, and a guard
// that throws if layout is read while a frame runs. Imported only by *.test.ts.

import type { Ctx } from "@/components/sky/draw/stars";

export interface Rect {
  x: number;
  y: number;
  w: number;
  h: number;
  alpha: number;
  fill: string;
}

export interface Line {
  from: [number, number];
  to: [number, number];
  alpha: number;
  stroke: string;
}

/** A context with the shape runFrame draws on. Every fillRect and line is kept for assertions. */
export function recordingCtx(): Ctx & { rects: Rect[]; lines: Line[]; clears: number; reset(): void } {
  let pen: [number, number] = [0, 0];
  const pending: Line[] = [];
  const ctx = {
    fillStyle: "" as string | CanvasGradient | CanvasPattern,
    strokeStyle: "" as string | CanvasGradient | CanvasPattern,
    globalAlpha: 1,
    lineWidth: 1,
    rects: [] as Rect[],
    lines: [] as Line[],
    clears: 0,
    fillRect(x: number, y: number, w: number, h: number) {
      ctx.rects.push({ x, y, w, h, alpha: ctx.globalAlpha, fill: String(ctx.fillStyle) });
    },
    clearRect() {
      ctx.clears++;
    },
    setTransform() {},
    beginPath() {
      pending.length = 0;
    },
    moveTo(x: number, y: number) {
      pen = [x, y];
    },
    lineTo(x: number, y: number) {
      pending.push({ from: pen, to: [x, y], alpha: 0, stroke: "" });
      pen = [x, y];
    },
    stroke() {
      for (const line of pending) ctx.lines.push({ ...line, alpha: ctx.globalAlpha, stroke: String(ctx.strokeStyle) });
      pending.length = 0;
    },
    reset() {
      ctx.rects.length = 0;
      ctx.lines.length = 0;
      ctx.clears = 0;
    },
  };
  return ctx;
}

/** The layout reads a frame must never make (docs/design/MOTION.md §10: "The loop never reads layout"). */
export const LAYOUT_READS = ["getBoundingClientRect", "getClientRects", "offsetWidth", "offsetHeight", "offsetTop", "offsetLeft", "clientWidth", "clientHeight", "scrollTop", "scrollHeight"] as const;

/**
 * A stand-in for a DOM element whose every layout read throws while a frame is running. The
 * frame's records point at these, so a frame that reached for layout would fail the test.
 */
export class GuardedElement {
  static inFrame = false;
  static reads: string[] = [];

  /** Run `fn` as a frame: any layout read inside it throws. */
  static frame<T>(fn: () => T): T {
    GuardedElement.inFrame = true;
    try {
      return fn();
    } finally {
      GuardedElement.inFrame = false;
    }
  }

  private read(name: string): number {
    GuardedElement.reads.push(name);
    if (GuardedElement.inFrame) throw new Error(`layout read inside a frame: ${name}`);
    return 0;
  }

  getBoundingClientRect() {
    this.read("getBoundingClientRect");
    return { left: 0, top: 0, width: 0, height: 0 };
  }
  getClientRects() {
    this.read("getClientRects");
    return [];
  }
  get offsetWidth() {
    return this.read("offsetWidth");
  }
  get offsetHeight() {
    return this.read("offsetHeight");
  }
  get offsetTop() {
    return this.read("offsetTop");
  }
  get offsetLeft() {
    return this.read("offsetLeft");
  }
  get clientWidth() {
    return this.read("clientWidth");
  }
  get clientHeight() {
    return this.read("clientHeight");
  }
  get scrollTop() {
    return this.read("scrollTop");
  }
  get scrollHeight() {
    return this.read("scrollHeight");
  }
}
