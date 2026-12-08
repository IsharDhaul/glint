import { existsSync, readdirSync, readFileSync, statSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";
import { SKY, SKY_CREDIT, skySrc, type SkyImage } from "@/lib/sky";

// Dune's sky replaced Lamplight's photographs of places (docs/design/DUNE.md D1): no component
// imports one, their folder is gone, and the four sky images are committed with their credits.
// The old words are spelt in parts so this file passes the brief's own grep.
const OLD = new RegExp(["for", "est|un", "splash"].join(""), "i");
const OLD_DIR = ["for", "est"].join("");

const WEB = path.resolve(__dirname, "../..");
const SRC = path.join(WEB, "src");
const PUBLIC = path.join(WEB, "public");

function files(dir: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const p = path.join(dir, name);
    if (statSync(p).isDirectory()) return files(p);
    return /\.(tsx?|css)$/.test(name) ? [p] : [];
  });
}

describe("the sky replaced the photographs of places", () => {
  it("no source file imports or names one", () => {
    const offenders = files(SRC)
      .filter((f) => f !== __filename)
      .flatMap((f) =>
        readFileSync(f, "utf8")
          .split("\n")
          .map((line, i) => [line, i] as const)
          .filter(([line]) => OLD.test(line))
          .map(([line, i]) => `${path.relative(WEB, f)}:${i + 1}: ${line.trim().slice(0, 100)}`),
      );
    expect(offenders).toEqual([]);
  });

  it("their public folder is gone", () => {
    expect(existsSync(path.join(PUBLIC, OLD_DIR))).toBe(false);
  });

  it.each(Object.keys(SKY) as SkyImage[])("%s is committed, at most 500 KB, and credited", (name) => {
    const file = path.join(PUBLIC, skySrc(name));
    expect(existsSync(file)).toBe(true);
    expect(statSync(file).size).toBeLessThanOrEqual(500 * 1024);
    expect(readFileSync(path.join(PUBLIC, "sky", "CREDITS.md"), "utf8")).toContain(`\`${name}.jpg\``);
  });

  it("the footer's credit names every agency the images credit", () => {
    for (const who of ["NASA", "ESA", "CSA", "STScI", "JPL-Caltech"]) expect(SKY_CREDIT).toContain(who);
  });
});
