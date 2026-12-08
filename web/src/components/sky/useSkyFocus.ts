"use client";

// The focus registry's hook (docs/design/MOTION.md §10): an exhibit registers its box, and the
// provider picks the active one: hovered first, else nearest the centre, else none. Dust gathers
// on the active box and its constellation draws.

import { type MotionValue, useMotionValue } from "motion/react";
import { type RefObject, useEffect } from "react";
import { useSkyEngine } from "@/components/sky/SkyProvider";

export interface SkyFocusOptions {
  /** Count this box as a stop on the rail at the right edge (one star per exhibit). Default true. */
  rail?: boolean;
  /** Leave the registry for now (a collapsed panel, a hidden tab). */
  disabled?: boolean;
}

/**
 * Register `ref`'s element as something the sky can point at. Returns a motion value that is 1
 * while it is the active box and 0 otherwise: a motion value, not state, so nothing re-renders
 * when the choice moves. Keyboard focus inside the element counts as hover. Without a provider
 * the value stays 0.
 */
export function useSkyFocus(ref: RefObject<Element | null>, options: SkyFocusOptions = {}): MotionValue<number> {
  const engine = useSkyEngine();
  const active = useMotionValue(0);
  const { rail = true, disabled = false } = options;
  useEffect(() => {
    const el = ref.current;
    if (!engine || !el || disabled) return;
    return engine.registerFocus(el, { rail, active }).stop;
  }, [engine, ref, rail, disabled, active]);
  return active;
}
