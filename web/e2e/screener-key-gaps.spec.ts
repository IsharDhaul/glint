import { expect, test } from "@playwright/test";
import { readFileSync } from "node:fs";
import path from "node:path";

// WT-52's finding 9, handed to WT-53: a key figure with no value shows n/m or a dash, and the
// reason is on the page in the build's own words, not only in a tooltip.

const rows = (JSON.parse(readFileSync(path.join(process.cwd(), "mocks", "companies.json"), "utf8")) as { rows: { ticker: string; notes: Record<string, { code: string; message: string }> }[] }).rows;
const note = (ticker: string, metric: string) => rows.find((r) => r.ticker === ticker)!.notes[metric]!;

test("a foreign filer's market cap is said to be n/m, with the build's reason", async ({ page }) => {
  await page.goto("/screener/SYN0003?mock=ok");
  const gaps = page.getByTestId("key-gaps");
  await expect(gaps).toContainText("Not shown for SYN0003, and why");
  await expect(gaps).toContainText(`Market cap, not meaningful: ${note("SYN0003", "market_cap").message}`);
});

test("a missing figure is said to be missing, with its reason; a company with every key figure has no such note", async ({ page }) => {
  await page.goto("/screener/SYN0010?mock=ok");
  await expect(page.getByTestId("key-gaps")).toContainText(`Revenue (TTM), missing: ${note("SYN0010", "revenue_ttm").message}`);
  await page.goto("/screener/SYN0004?mock=ok");
  await expect(page.getByRole("heading", { level: 1 })).toContainText("SYN0004");
  await expect(page.getByTestId("key-gaps")).toHaveCount(0);
});
