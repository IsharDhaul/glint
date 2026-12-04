// format.ts against the table the model gateway's formatter is held to (PLAN.md §4.5: figures a
// model reads must match the page). engine/tests/llm/test_format.py runs engine/glint/llm/format.py
// over the same table, so a change to either formatter that the other doesn't copy fails a test.
// Added by WT-21 (an ownership exception recorded in docs/decisions/WT-21.md).

import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import * as fmt from "./format";

type Case = { fn: string; args: unknown[]; out: string };

const TABLE = new URL("../../../engine/tests/fixtures/llm/format_parity.json", import.meta.url);
const { cases } = JSON.parse(readFileSync(TABLE, "utf8")) as { cases: Case[] };

const FUNCTIONS = fmt as unknown as Record<string, (...args: unknown[]) => string>;

/** `{ special: "NaN" | "Infinity" | "-Infinity" }` stands for a number JSON can't hold. */
function decode(a: unknown): unknown {
  return a !== null && typeof a === "object" && "special" in a ? Number((a as { special: string }).special) : a;
}

describe("format.ts parity table", () => {
  it("has cases", () => {
    expect(cases.length).toBeGreaterThan(100);
  });

  it.each(cases.map((c) => [`${c.fn}(${JSON.stringify(c.args)})`, c] as const))("%s", (_label, c) => {
    const f = FUNCTIONS[c.fn];
    expect(f, `format.ts has no ${c.fn}`).toBeTypeOf("function");
    expect(f!(...c.args.map(decode))).toBe(c.out);
  });
});
