import { readFileSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

// Type in the Almanac theme (docs/decisions/ui-upgrade.md): Plex Sans for words and heads, Plex Mono
// (tabular) for figures, tickers, dates and ids. Fonts are self-hosted, so the page never waits on
// a font CDN.

const tokens = readFileSync(path.resolve(__dirname, "../app/tokens.css"), "utf8");
const css = readFileSync(path.resolve(__dirname, "../app/globals.css"), "utf8");
const layout = readFileSync(path.resolve(__dirname, "../app/layout.tsx"), "utf8");

describe("type", () => {
  it("maps each family to its token", () => {
    expect(tokens).toMatch(/--font-words: "IBM Plex Sans"/);
    expect(tokens).toMatch(/--font-numbers: "IBM Plex Mono"/);
    expect(tokens).toMatch(/--font-code: "IBM Plex Mono"/);
  });

  it("sets figures and dates in Plex Mono, and every table, with tabular figures", () => {
    const rule = /\.num,\s*time,\s*input\[inputmode="decimal"\]\s*\{([^}]*)\}/.exec(css);
    expect(rule, "the .num / time rule").not.toBeNull();
    expect(rule?.[1]).toContain("font-family: var(--font-numbers)");
    expect(rule?.[1]).toContain("font-variant-numeric: tabular-nums");
    const table = /\n\s*table\s*\{([^}]*)\}/.exec(css);
    expect(table?.[1]).toContain("font-variant-numeric: tabular-nums");
  });

  it("self-hosts every weight it uses", () => {
    for (const f of ["ibm-plex-sans/400", "ibm-plex-sans/500", "ibm-plex-sans/600", "ibm-plex-mono/400", "ibm-plex-mono/500", "ibm-plex-mono/600"])
      expect(layout).toContain(`@fontsource/${f}.css`);
    expect(layout).not.toMatch(/fonts\.googleapis|next\/font\/google/);
  });
});
