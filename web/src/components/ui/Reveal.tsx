"use client";

import { type HTMLAttributes, type ReactNode, useEffect, useRef } from "react";
import { useSkyEngine } from "@/components/sky/SkyProvider";

/**
 * Rise on enter, scrubbed (docs/design/MOTION.md §5): the element rises 22 px and fades in over
 * the last 30% of the window's height, tied to scroll position, so scrolling back reverses it.
 * Nothing plays once and stays.
 *
 * - The end state is the default: with no script, no sky, or reduced motion, it is simply shown.
 * - Content in the first window at the top of a page never waits; it is shown at once.
 * - Where the browser has view() timelines, CSS drives it off the main thread
 *   (components/sky/sky.css, inside @supports). Elsewhere (Firefox) the sky's loop drives a motion
 *   value. Either way only opacity and translate change.
 * - The last card on a page reaches full opacity at the bottom of the page: its stretch of scroll
 *   is shortened to what is left (lib/motion/reveal.ts).
 */
export function Reveal({
  as: Tag = "div",
  className = "",
  children,
  ...rest
}: {
  /** The element to render. */
  as?: "div" | "section" | "article" | "li" | "figure";
  className?: string;
  children?: ReactNode;
} & Omit<HTMLAttributes<HTMLElement>, "className" | "children">) {
  const ref = useRef<HTMLElement>(null);
  const engine = useSkyEngine();
  useEffect(() => {
    const el = ref.current;
    if (!engine || !el) return;
    return engine.registerReveal(el);
  }, [engine]);
  return (
    // One ref type for five tags: each is an HTMLElement.
    <Tag ref={ref as never} className={`reveal ${className}`} {...rest}>
      {children}
    </Tag>
  );
}
