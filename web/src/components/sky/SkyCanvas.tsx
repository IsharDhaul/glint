"use client";

// The sky's canvas (docs/design/MOTION.md §10): stars at three depths, dust, the constellation and
// the rail. It only hands its element to the engine; what is drawn is in sky/draw/*.ts, and the
// engine reaches it through a SkyRenderer so the canvas can be swapped later.

import { type ReactNode, useEffect, useRef } from "react";
import { useSkyEngine } from "@/components/sky/SkyProvider";

/**
 * The part of the sky that stays in the window: a sticky frame holding the canvas, and whatever
 * moves behind it (`children`: the photo layers while the sky is moving).
 */
export function SkyCanvas({ children }: { children?: ReactNode }) {
  const engine = useSkyEngine();
  const wrap = useRef<HTMLDivElement>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  useEffect(() => engine?.setCanvas(canvas.current, wrap.current), [engine]);
  return (
    <div ref={wrap} className="sky-view">
      {children}
      <canvas ref={canvas} className="sky-canvas" data-sky-canvas="" />
    </div>
  );
}
