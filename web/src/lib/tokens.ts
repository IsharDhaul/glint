// The design tokens' names, for code that can't use a class: canvas charts (Lightweight Charts),
// SVG attributes, tests. Values live only in app/tokens.css (one source); tokens.test.ts checks that
// both themes define every name here and that every contrast rule holds in both.

import type { components } from "@/lib/api/types";

/** `Theme` from contracts/enums.py, through the generated types. */
export type Theme = components["schemas"]["Theme"];

export const THEMES = ["night", "assay"] as const satisfies readonly Theme[];
export const DEFAULT_THEME: Theme = "night";
export const THEME_LABEL: Record<Theme, string> = { night: "Night", assay: "Assay" };

/** Colour roles each theme sets. */
export const COLOR_TOKENS = [
  "ground",
  "paper",
  "dune",
  "well",
  "raised",
  "band",
  "band-ink",
  "band-soft",
  "ink",
  "ink-soft",
  "muted",
  "brand",
  "brand-soft",
  "on-brand",
  "hand",
  "hand-ink",
  "pos",
  "neg",
  "caution",
  "caution-wash",
  "nodata",
  "line",
  "line-strong",
  "chart-b",
  "agent-analyst",
  "agent-risk",
  "agent-pm",
  "banner",
  "on-banner",
  "scrim",
] as const;
export type ColorToken = (typeof COLOR_TOKENS)[number] | "chart-a" | "chart-c" | "row-hover" | "up" | "down";

/** `var(--name)`, for SVG attributes and inline styles that must follow the theme. */
export const cssVar = (name: ColorToken): string => `var(--${name})`;
