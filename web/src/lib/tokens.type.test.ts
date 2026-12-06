import { readFileSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

// Type as in PLAN.md §4.9: Atkinson for words, Plex Sans (tabular) for numbers and dates, Plex
// Mono for ids. Fonts are self-hosted, so the page never waits on a font CDN.

const tokens = readFileSync(path.resolve(__dirname, "../app/tokens.css"), "utf8");
const css = readFileSync(path.resolve(__dirname, "../app/globals.css"), "utf8");
const layout = readFileSync(path.resolve(__dirname, "../app/layout.tsx"), "utf8");

describe("type", () => {
  it("maps each family to its token", () => {
    expect(tokens).toMatch(/--font-words: "Atkinson Hyperlegible Next"/);
    expect(tokens).toMatch(/--font-numbers: "IBM Plex Sans"/);
    expect(tokens).toMatch(/--font-code: "IBM Plex Mono"/);
  });

  it("adds Lamplight's display face and the wordmark face (HANDOFF.md §2)", () => {
    expect(tokens).toMatch(/--font-display: "Fraunces Variable"/);
    expect(tokens).toMatch(/--font-wordmark: "Cormorant Garamond"/);
    expect(layout).toContain("@fontsource-variable/fraunces/opsz.css");
    expect(layout).toContain("@fontsource/cormorant-garamond/700.css");
  });

  it("sets numbers, tables and dates in Plex Sans with tabular figures", () => {
    const rule = /\.num,\s*table,\s*time,\s*input\[inputmode="decimal"\]\s*\{([^}]*)\}/.exec(css);
    expect(rule, "the .num / table / time rule").not.toBeNull();
    expect(rule?.[1]).toContain("font-family: var(--font-numbers)");
    expect(rule?.[1]).toContain("font-variant-numeric: tabular-nums");
  });

  it("self-hosts every weight it uses", () => {
    for (const f of ["atkinson-hyperlegible-next/400", "atkinson-hyperlegible-next/600", "ibm-plex-sans/400", "ibm-plex-sans/600", "ibm-plex-mono/400"])
      expect(layout).toContain(`@fontsource/${f}.css`);
    expect(layout).not.toMatch(/fonts\.googleapis|next\/font\/google/);
  });
});
