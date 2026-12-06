import { readdirSync, readFileSync, statSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

// Tables and dense grids belong to the screener (docs/design/HANDOFF.md, the audit's main
// finding: every page borrowed the screener's look). The table kit may be imported only by the
// screener, the fund's ledger, the valuation comps table and the kitchen sink. A new page that
// reaches for a table should reach for its own register instead (report, canvas, timeline, lanes).

const SRC = path.resolve(__dirname, "..");
const ALLOWED = ["components/screener/", "components/fund/Ledger", "components/research/Comps", "app/dev/kitchen-sink/", "components/ui/Table.tsx"];
const TABLE_IMPORT = /from "@\/components\/ui\/Table"|from "@tanstack\/react-table"/;

function files(dir: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const p = path.join(dir, name);
    if (statSync(p).isDirectory()) return files(p);
    return /\.tsx?$/.test(name) && !/\.test\.tsx?$/.test(name) ? [p] : [];
  });
}

describe("tables stay in the screener", () => {
  it("only the screener, the ledger, the comps table and the kitchen sink import the table kit", () => {
    const offenders = files(SRC)
      .filter((f) => TABLE_IMPORT.test(readFileSync(f, "utf8")))
      .map((f) => path.relative(SRC, f).split(path.sep).join("/"))
      .filter((rel) => !ALLOWED.some((a) => rel.startsWith(a)));
    expect(offenders).toEqual([]);
  });
});
