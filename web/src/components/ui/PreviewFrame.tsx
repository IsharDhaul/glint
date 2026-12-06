"use client";

import { useEffect, useState, type ReactNode } from "react";
import { Button } from "@/components/ui/Button";
import { Provenance } from "@/components/ui/Provenance";
import { useReducedMotion } from "@/components/ui/motion";

/**
 * A preview of a module on sample data (motion rule 3, HANDOFF.md §2; CLAUDE.md principle 13).
 * It always carries its label, Illustrative or Fictional. A replay runs only while the frame is
 * on screen, can be paused, and stops after three loops; reduced motion shows the final frame.
 * `children` receives the current step, so the preview decides what each step shows.
 */
export function PreviewFrame({
  kind,
  detail,
  steps,
  stepMs = 1600,
  maxLoops = 3,
  children,
  className = "",
}: {
  kind: "illustrative" | "fictional";
  detail?: ReactNode;
  /** How many steps one replay has. 1 means a still preview with no controls. */
  steps: number;
  stepMs?: number;
  maxLoops?: number;
  children: (step: number) => ReactNode;
  className?: string;
}) {
  const reduced = useReducedMotion();
  const [node, setNode] = useState<HTMLDivElement | null>(null);
  const [visible, setVisible] = useState(false);
  const [paused, setPaused] = useState(false);
  const [tick, setTick] = useState(0);
  const last = steps - 1;
  const done = tick >= steps * maxLoops - 1;
  const playing = steps > 1 && visible && !paused && !reduced && !done;

  useEffect(() => {
    if (!node || typeof IntersectionObserver !== "function") return;
    const io = new IntersectionObserver(([e]) => setVisible(Boolean(e?.isIntersecting)), { threshold: 0.4 });
    io.observe(node);
    return () => io.disconnect();
  }, [node]);

  useEffect(() => {
    if (!playing) return;
    const t = setInterval(() => setTick((n) => n + 1), stepMs);
    return () => clearInterval(t);
  }, [playing, stepMs]);

  const step = reduced || done ? last : tick % steps;
  return (
    <div ref={setNode} className={className}>
      <div className="mb-2.5 flex items-center justify-between gap-3">
        <Provenance kind={kind} detail={detail} />
        {steps > 1 && !reduced && (
          <Button
            variant="ghost"
            onClick={() => {
              if (done) setTick(0);
              else setPaused((p) => !p);
            }}
          >
            {done ? "Replay" : paused ? "Play" : "Pause"}
          </Button>
        )}
      </div>
      {children(step)}
    </div>
  );
}
