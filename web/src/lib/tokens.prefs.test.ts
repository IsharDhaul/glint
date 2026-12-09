import { describe, expect, it } from "vitest";
import { PREFS_SCRIPT, scriptLiteral } from "@/lib/prefs";

// PREFS_SCRIPT runs in <head> before first paint. It must apply a valid stored theme and density,
// ignore anything else (leaving the server's Night default), and survive blocked storage.

function run(stored: Record<string, string | null>, opts: { throws?: boolean } = {}) {
  const dataset: Record<string, string> = { theme: "night", density: "compact" };
  const localStorage = {
    getItem: (k: string) => {
      if (opts.throws) throw new Error("SecurityError");
      return stored[k] ?? null;
    },
  };
  new Function("document", "localStorage", PREFS_SCRIPT)({ documentElement: { dataset } }, localStorage);
  return dataset;
}

describe("PREFS_SCRIPT", () => {
  it("applies a stored Assay theme and comfortable density", () => {
    expect(run({ "glint.theme": "assay", "glint.density": "comfortable" })).toEqual({ theme: "assay", density: "comfortable" });
  });

  it("ignores an unknown theme or density, keeping the defaults", () => {
    expect(run({ "glint.theme": "light", "glint.density": "huge" })).toEqual({ theme: "night", density: "compact" });
    expect(run({ "glint.theme": "" })).toEqual({ theme: "night", density: "compact" });
  });

  it("keeps the defaults when storage is blocked", () => {
    expect(run({}, { throws: true })).toEqual({ theme: "night", density: "compact" });
  });
});

describe("scriptLiteral", () => {
  it("escapes what could close the script tag or break the line", () => {
    const out = scriptLiteral(["</script><b>", "a\u2028b\u2029c"]);
    expect(out).not.toMatch(/[<>/\u2028\u2029]/);
    expect(JSON.parse(out)).toEqual(["</script><b>", "a\u2028b\u2029c"]);
  });

  it("leaves plain keys as they were", () => {
    expect(scriptLiteral("glint.theme")).toBe('"glint.theme"');
  });
});
