"use client";

import { useEffect, useState, type RefObject } from "react";
import type { ColorToken } from "@/lib/tokens";

/**
 * A token's colour as `rgba(r, g, b, a)`, resolved inside `el` (so a [data-theme] ancestor
 * counts). Canvas libraries can't read `var()` or parse OKLCH, so the browser paints the colour
 * onto a 1×1 canvas and the pixel is read back.
 */
export function resolveColor(name: ColorToken, el: Element = document.documentElement): string {
  const value = getComputedStyle(el).getPropertyValue(`--${name}`).trim();
  if (!value) return "rgba(0, 0, 0, 0)";
  const probe = document.createElement("span");
  probe.style.color = value;
  el.appendChild(probe);
  const computed = getComputedStyle(probe).color; // color-mix() and var() resolved
  probe.remove();
  const ctx = document.createElement("canvas").getContext("2d", { willReadFrequently: true });
  if (!ctx) return computed;
  ctx.clearRect(0, 0, 1, 1);
  ctx.fillStyle = computed;
  ctx.fillRect(0, 0, 1, 1);
  const [r, g, b, a] = ctx.getImageData(0, 0, 1, 1).data;
  return `rgba(${r}, ${g}, ${b}, ${Math.round(((a ?? 255) / 255) * 1000) / 1000})`;
}

/** The theme in force at `el`: the nearest [data-theme] ancestor, else Night. */
function themeAt(el: Element | null): string {
  return el?.closest("[data-theme]")?.getAttribute("data-theme") ?? "night";
}

/**
 * Resolved colours for `names`, re-read whenever the theme changes (on <html> or any ancestor).
 * Returns null until mounted.
 */
export function useTokenColors<T extends ColorToken>(ref: RefObject<Element | null>, names: readonly T[]): Record<T, string> | null {
  const [colors, setColors] = useState<Record<T, string> | null>(null);
  const key = names.join(",");
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const read = () => setColors(Object.fromEntries(key.split(",").map((n) => [n, resolveColor(n as T, el)])) as Record<T, string>);
    read();
    let last = themeAt(el);
    const obs = new MutationObserver(() => {
      const now = themeAt(el);
      if (now !== last) {
        last = now;
        read();
      }
    });
    obs.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"], subtree: true });
    return () => obs.disconnect();
  }, [ref, key]);
  return colors;
}
