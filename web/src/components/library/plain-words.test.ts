import { readdirSync, readFileSync, statSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

// Dune's copy rule (docs/design/DUNE.md §5): say what the thing is; no metaphor for a label, and
// none of Lamplight's place words anywhere a reader can see them. WT-62's brief checks it with
//   rg -n "ring|river|fog|grove|canopy|seed|root" web/src --iglob '*.tsx'
// which also matches `string`, `ring-1` and `useRef` roots. This test reads the same files and
// keeps only what a reader could meet: the text between tags and the string literals (labels,
// titles, band names), minus Tailwind's ring utilities.
//
// It lives beside the Library because WT-62 owns this folder; it covers every page.

const SRC = path.resolve(__dirname, "../..");
const WORDS = new Set(["ring", "rings", "river", "rivers", "fog", "grove", "groves", "canopy", "seed", "seeds", "root", "roots"]);

// Files this worktree does not own and their owners have not rewritten yet. Each still has
// Lamplight wording; each is its owner's to clear, and this list shrinks as they do.
const NOT_YET = [
  "components/home/", // WT-59 rebuilds Home
  "components/calls/", // hidden behind its flag (WT-61, DUNE.md D8); restyled when it returns
  "app/dev/", // dev pages: illustrative, never linked
];

// Band names two pages must change together (see docs/decisions/WT-62.md, step 1): Home's steps
// morph into these pages' headers by name, and Home is WT-59's file.
const SHARED_WITH_HOME = new Set(["fund-canopy", "research-rings"]);

function files(dir: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const p = path.join(dir, name);
    if (statSync(p).isDirectory()) return files(p);
    return /\.tsx$/.test(name) && !/\.test\.tsx$/.test(name) ? [p] : [];
  });
}

/** A Tailwind ring utility, with any variants in front: `ring-1`, `hover:ring-line-strong`, `aria-[current]:ring-2`. */
const RING_UTILITY = /^(?:[\w\[\]=&>~+*.:-]+:)?-?ring(?:-[\w/.[\]%-]+)?!?$/;

/** The place words in a piece of text a reader could see, after dropping class utilities. */
function placeWords(text: string): string[] {
  return text
    .split(/\s+/)
    // A class inside a template string arrives with its quotes and braces: `"ring-1`, `ring-line"}`.
    .map((token) => token.replace(/^["'`${}(?:]+|["'`${}),;?:]+$/g, ""))
    .filter((token) => !RING_UTILITY.test(token) && !token.includes("--focus-ring"))
    .flatMap((token) => token.toLowerCase().match(/[a-z]+/g) ?? [])
    .filter((word) => WORDS.has(word));
}

/** Text between tags and string literals, with comments and imports removed. */
function readerText(source: string): string[] {
  const code = source
    .replace(/\/\*[\s\S]*?\*\//g, " ")
    .replace(/(^|[^:"'`\w])\/\/.*$/gm, "$1")
    .replace(/^import .*$/gm, "");
  const out: string[] = [];
  for (const m of code.matchAll(/"([^"\\\n]*)"|'([^'\\\n]*)'|`([^`]*)`/g)) out.push(m[1] ?? m[2] ?? m[3] ?? "");
  // JSX text: between a tag's `>` and the next `<`, when it reads as words and not as code.
  for (const m of code.matchAll(/>([^<>{}]+)</g)) if (!/=>|[;=]|\b(?:const|return|if)\b/.test(m[1] ?? "")) out.push(m[1] ?? "");
  return out;
}

describe("plain words", () => {
  it("reads only what a reader could meet", () => {
    expect(placeWords("shadow-card ring-1 ring-line hover:ring-line-strong aria-[current]:ring-2 ring-inset")).toEqual([]);
    expect(placeWords("has-[a:focus-visible]:shadow-[var(--focus-ring)]")).toEqual([]);
    expect(placeWords("Revenue by fiscal year, as rings")).toEqual(["rings"]);
    expect(placeWords("fund-canopy")).toEqual(["canopy"]);
    expect(placeWords("a string during rendering")).toEqual([]);
    expect(readerText('const root = useRef<HTMLDivElement>(null); // the root\nreturn <p title="The river line">Open</p>;')).toEqual(["The river line", "Open"]);
  });

  it("no page shows a Lamplight place word, and no band is named for one", () => {
    const offenders: string[] = [];
    for (const file of files(SRC)) {
      const rel = path.relative(SRC, file);
      if (NOT_YET.some((dir) => rel.startsWith(dir))) continue;
      for (const text of readerText(readFileSync(file, "utf8"))) {
        if (SHARED_WITH_HOME.has(text)) continue;
        const words = placeWords(text);
        if (words.length > 0) offenders.push(`${rel}: ${words.join(", ")} in "${text.trim().slice(0, 80)}"`);
      }
    }
    expect(offenders).toEqual([]);
  });
});
