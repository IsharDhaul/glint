"use client";

import { animate, type MotionValue, motionValue, useMotionValueEvent } from "motion/react";
import { useEffect, useRef } from "react";
import { useReducedMotion } from "@/components/ui/motion";
import { CURVE, DURATION } from "@/lib/motion/tokens";

// useMotionValueEvent needs a motion value even when none is given; this one never changes.
const fallback = motionValue(0);

/**
 * A figure that counts up to its value. The final text is always in the page: on the server, for
 * screen readers, and as an invisible copy that holds the width. The counting copy fills that
 * same box and right-aligns its digits inside it, so neither box ever moves (fix-layout-shift). Counting writes the visible copy's text directly; React
 * renders once.
 *
 * - `run`: count from 0 once it turns true (an exhibit's play).
 * - `progress`: or follow a motion value from 0 to 1 (the proof row, tied to scroll); the count
 *   only goes up, so scrolling back holds it.
 */
export function Count({
  value,
  format,
  run,
  progress,
  delay = 0,
  ms = DURATION.slow * 2,
  className = "",
}: {
  value: number;
  format: (v: number) => string;
  run?: boolean;
  progress?: MotionValue<number> | null;
  delay?: number;
  ms?: number;
  className?: string;
}) {
  const shown = useRef<HTMLSpanElement>(null);
  const best = useRef(0);
  const reduced = useReducedMotion();
  const text = format(value);

  const write = (v: number) => {
    if (shown.current) shown.current.textContent = format(v);
  };

  // Tied to scroll: start where the scroll already is (a reload halfway down starts part counted).
  useEffect(() => {
    if (!progress) return;
    if (reduced) {
      best.current = 1;
      write(value);
      return;
    }
    best.current = Math.min(1, Math.max(0, progress.get()));
    write(best.current >= 1 ? value : value * best.current);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [progress, reduced, value]);

  useEffect(() => {
    if (progress) return;
    // Reduced motion: the final figure, always. The setting can arrive after hydration, when a
    // count has already begun; stopping it there would leave the figure part counted.
    if (reduced) {
      write(value);
      return;
    }
    if (!run) return;
    write(0);
    const controls = animate(0, value, { duration: ms / 1000, delay: delay / 1000, ease: CURVE.enter, onUpdate: write, onComplete: () => write(value) });
    return () => controls.stop();
    // `write` reads the current ref and format; the count restarts only when it is asked to run again.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [run, value, ms, delay, progress, reduced]);

  useMotionValueEvent(progress ?? fallback, "change", (p) => {
    if (!progress || reduced) return;
    const t = Math.min(1, Math.max(best.current, p));
    if (t === best.current) return;
    best.current = t;
    write(t >= 1 ? value : value * t);
  });

  return (
    <span className={`inline-grid text-right ${className}`}>
      <span aria-hidden className="invisible [grid-area:1/1]">
        {text}
      </span>
      <span ref={shown} aria-hidden className="[grid-area:1/1]">
        {text}
      </span>
      <span className="sr-only">{text}</span>
    </span>
  );
}
