"use client";

// The sky's provider (docs/design/MOTION.md §10): mounted once in the root layout. It owns the
// engine (the loop, the focus registry, the working state) and survives route changes.

import { MotionConfig } from "motion/react";
import { usePathname } from "next/navigation";
import { createContext, type ReactNode, type RefObject, use, useEffect, useMemo, useRef, useState, useSyncExternalStore } from "react";
import { prefersReducedMotion, useReducedMotion } from "@/components/ui/motion";
import { type SkySignals, useSkySignals } from "@/lib/motion/signals";
import { SkyEngine } from "@/components/sky/engine";
import type { SkyWork } from "@/components/sky/work";

export type { SkyWork } from "@/components/sky/work";

/** What a page may ask of the sky. The contract is recorded in docs/decisions/WT-58.md. */
export interface Sky {
  /**
   * Tell the sky what Nebula is doing (MOTION.md §9). `target`: for `sent` and `streaming`, the
   * prompt bar; for `done`, the result. `idle` and `failed` ignore it. An event, not a frame: call
   * it when the state changes.
   */
  setWork(state: SkyWork, target?: RefObject<Element | null>): void;
}

interface SkyContextValue {
  engine: SkyEngine;
  signals: SkySignals;
  sky: Sky;
}

const SkyContext = createContext<SkyContextValue | null>(null);

const NO_SKY: Sky = { setWork: () => {} };

/** The sky's working-state API. Without a provider (a unit test, a story) it does nothing. */
export function useSky(): Sky {
  return use(SkyContext)?.sky ?? NO_SKY;
}

/** The engine, for the sky's own hooks and components. Null without a provider. */
export function useSkyEngine(): SkyEngine | null {
  return use(SkyContext)?.engine ?? null;
}

/** The sky's signals as motion values, for components that move with it. Null without a provider. */
export function useSkyMotion(): SkySignals | null {
  return use(SkyContext)?.signals ?? null;
}

const subscribeNothing = () => () => {};

/** True while the sky holds one settled frame (reduced motion, or a slow device's last step-down). */
export function useSkyStill(): boolean {
  const engine = useSkyEngine();
  return useSyncExternalStore(engine?.subscribe ?? subscribeNothing, engine?.getStill ?? (() => false), () => false);
}

export function SkyProvider({ children }: { children: ReactNode }) {
  const signals = useSkySignals();
  const [engine] = useState(() => new SkyEngine(signals));
  const reduced = useReducedMotion();
  const pathname = usePathname();

  useEffect(() => {
    // Decide still or moving before the loop can run a frame. The hook's value is false while
    // hydrating, so read the setting itself: under reduced motion not one frame of motion is drawn.
    engine.setStill(prefersReducedMotion());
    engine.start();
    return () => engine.stop();
  }, [engine]);

  useEffect(() => {
    // `reduced` changing is the signal; the setting itself is the value.
    engine.setStill(prefersReducedMotion());
  }, [engine, reduced]);

  // A route change: the field eases in the direction of travel. Back (and forward) through history
  // arrive as popstate before the new path renders; anything else is a step forward.
  const back = useRef(false);
  const shown = useRef(pathname);
  useEffect(() => {
    const onPop = () => {
      back.current = true;
    };
    window.addEventListener("popstate", onPop);
    return () => window.removeEventListener("popstate", onPop);
  }, []);
  useEffect(() => {
    if (shown.current === pathname) return;
    shown.current = pathname;
    engine.navigate(back.current ? -1 : 1);
    back.current = false;
  }, [engine, pathname]);

  const value = useMemo<SkyContextValue>(
    () => ({
      engine,
      signals,
      sky: { setWork: (state, target) => engine.setWork(state, target === undefined ? undefined : target.current) },
    }),
    [engine, signals],
  );

  return (
    <SkyContext value={value}>
      {/* The Settings toggle reduces Motion's animations too; the system setting already does (providers.tsx). */}
      <MotionConfig reducedMotion={reduced ? "always" : "user"}>{children}</MotionConfig>
    </SkyContext>
  );
}
