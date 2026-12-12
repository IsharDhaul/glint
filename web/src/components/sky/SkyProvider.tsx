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
  /**
   * The first arrival at Nebula (MOTION.md §9a, WT-73): the dust turns once round `target` (the
   * composer's bar) and closes to a ring on its edge. Does nothing under reduced motion or on a
   * still sky. An event: call it once, as the composer lands.
   */
  arrive(target: RefObject<Element | null>): void;
}

interface SkyContextValue {
  engine: SkyEngine;
  signals: SkySignals;
  sky: Sky;
}

const SkyContext = createContext<SkyContextValue | null>(null);

const NO_SKY: Sky = { setWork: () => {}, arrive: () => {} };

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

  // A route change: the field eases in the direction of travel. A step through history arrives as
  // popstate before the new path renders: back goes left, forward goes right (the Navigation API
  // says which; without it, history is taken as back). Anything else is a step forward.
  const history = useRef({ direction: 0 as -1 | 0 | 1, at: 0, index: -1 });
  const shown = useRef(pathname);
  useEffect(() => {
    const entryIndex = (): number => (window as Window & { navigation?: { currentEntry?: { index: number } | null } }).navigation?.currentEntry?.index ?? -1;
    history.current.index = entryIndex();
    const onPop = () => {
      const index = entryIndex();
      const was = history.current.index;
      history.current = { direction: index >= 0 && was >= 0 && index > was ? 1 : -1, at: performance.now(), index };
    };
    // A link or router.push: remember where history now is, for the next popstate to compare with.
    const onMove = () => {
      history.current.index = entryIndex();
    };
    window.addEventListener("popstate", onPop);
    window.addEventListener("pageshow", onMove);
    return () => {
      window.removeEventListener("popstate", onPop);
      window.removeEventListener("pageshow", onMove);
    };
  }, []);
  useEffect(() => {
    if (shown.current === pathname) return;
    shown.current = pathname;
    // A popstate that changed only the query (no new path) must not colour a later link click.
    const pop = history.current;
    const fromHistory = pop.direction !== 0 && performance.now() - pop.at < 1500;
    engine.navigate(fromHistory ? (pop.direction as 1 | -1) : 1);
    pop.direction = 0;
    pop.index = (window as Window & { navigation?: { currentEntry?: { index: number } | null } }).navigation?.currentEntry?.index ?? -1;
  }, [engine, pathname]);

  const value = useMemo<SkyContextValue>(
    () => ({
      engine,
      signals,
      sky: {
        setWork: (state, target) => {
          // The contract says it never throws: the sky is decoration, and a caller's request must
          // not fail because of it.
          try {
            engine.setWork(state, target === undefined ? undefined : target.current);
          } catch {
            // Nothing to do: the text beside the prompt carries the state.
          }
        },
        arrive: (target) => {
          // Decoration too: an arrival never fails because of the sky.
          try {
            engine.arrive(target.current);
          } catch {
            // Nothing to do: the words are in the composer whatever the sky does.
          }
        },
      },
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
