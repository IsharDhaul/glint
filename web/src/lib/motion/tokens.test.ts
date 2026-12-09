import { readFileSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";
import { AMBIENT, CURVE, DURATION, MOTION_CSS, MOTION_VARS, seconds, SPRING } from "@/lib/motion/tokens";

const ROOT = path.resolve(__dirname, "../../../..");
const SPEC = readFileSync(path.join(ROOT, "docs/design/MOTION.md"), "utf8");
const SECTION = SPEC.slice(SPEC.indexOf("## 2. Tokens"), SPEC.indexOf("## 3."));

/** The rows of the table under a heading word in §2: [token, value cell]. */
function rows(after: string): [string, string][] {
  const from = SECTION.indexOf(`\n${after}\n`);
  const lines = SECTION.slice(from).split("\n").slice(2);
  const out: [string, string][] = [];
  for (const line of lines.slice(lines.findIndex((l) => l.startsWith("|")))) {
    if (!line.startsWith("|")) break;
    const cells = line.split("|").map((c) => c.trim());
    const name = /^`(\w+)`$/.exec(cells[1] ?? "")?.[1];
    if (name) out.push([name, cells[2] ?? ""]);
  }
  return out;
}

describe("motion tokens are MOTION.md §2, exactly", () => {
  it("durations", () => {
    const spec = Object.fromEntries(rows("Durations").map(([name, ms]) => [name, Number.parseInt(ms, 10)]));
    expect(spec).toEqual(DURATION);
  });

  it("curves (linear has no bezier: it is for anything scrubbed by scroll)", () => {
    const spec = Object.fromEntries(
      rows("Curves")
        .filter(([name]) => name !== "linear")
        .map(([name, cell]) => [name, cell.split(",").map(Number)]),
    );
    expect(spec).toEqual(CURVE);
  });

  it("springs", () => {
    const spec = Object.fromEntries(
      rows("Springs (Motion's `stiffness / damping / mass`)").map(([name, cell]) => {
        const [stiffness, damping, mass] = cell.split("/").map(Number);
        return [name, { stiffness, damping, mass }];
      }),
    );
    expect(spec).toEqual(SPRING);
  });

  it("ambient timings named in the table", () => {
    expect(SECTION).toContain("twinkle period 6 to 18 s");
    expect(SECTION).toContain("constellation draw 3.2 s");
    expect(SECTION).toContain("per word 160 apart");
    expect(AMBIENT).toMatchObject({ skyFadeIn: DURATION.ambient, twinkleMin: 6000, twinkleMax: 18000, constellationDraw: 3200, sceneWordGap: 160 });
  });
});

describe("CSS reads the same numbers", () => {
  it("every duration and curve is a custom property", () => {
    expect(MOTION_VARS["--dur-base"]).toBe("240ms");
    expect(MOTION_VARS["--dur-slow"]).toBe("400ms");
    expect(MOTION_VARS["--ease-standard"]).toBe("cubic-bezier(0.2, 0, 0, 1)");
    expect(MOTION_VARS["--ease-enter"]).toBe("cubic-bezier(0.05, 0.7, 0.1, 1)");
    expect(MOTION_VARS["--ease-exit"]).toBe("cubic-bezier(0.3, 0, 0.8, 0.15)");
    for (const name of Object.keys(DURATION)) expect(MOTION_CSS).toContain(`--dur-${name}:${DURATION[name as keyof typeof DURATION]}ms`);
    expect(MOTION_CSS.startsWith(":root{")).toBe(true);
  });

  it("no new name collides with a Lamplight token still in tokens.css", () => {
    const css = readFileSync(path.join(ROOT, "web/src/app/tokens.css"), "utf8");
    const taken = new Set([...css.matchAll(/^\s*(--(?:dur|ease)-[\w-]+):/gm)].map((m) => m[1]));
    expect(Object.keys(MOTION_VARS).filter((name) => taken.has(name))).toEqual([]);
  });

  it("seconds() converts for Motion", () => {
    expect(seconds("base")).toBe(0.24);
    expect(seconds("scene")).toBe(0.7);
  });
});
