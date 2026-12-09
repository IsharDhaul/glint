import { expect, test } from "@playwright/test";

// The Library (docs/design/HANDOFF.md §5, WT-51; plain tiles, WT-62): four cards that say how
// much is behind them, and what was opened lately in this browser.

test("each tile has a count, a title and one line, and the counts are the API's", async ({ page }) => {
  await page.goto("/library?mock=ok");
  const tiles = page.getByRole("list", { name: "Library" }).getByRole("listitem");
  await expect(tiles).toHaveCount(4);
  await expect(tiles.nth(0)).toContainText("3 screens, 2 watchlists");
  await expect(tiles.nth(0)).toContainText("Your screens and watchlists, with what changed since the last build.");
  await expect(tiles.nth(1)).toContainText("12 presets");
  // The line's count is the same count, in words: never a fixed "Twelve".
  await expect(tiles.nth(1)).toContainText("Twelve starting points from published strategies, each with what it misses.");
  await expect(tiles.nth(2)).toContainText(/\d+ metrics/);
  await expect(tiles.nth(3)).toContainText("Methodology");
  await expect(page.getByRole("region", { name: "Recently opened" })).toContainText("Nothing yet.");
});

test("what you open is listed under Recently opened, newest first", async ({ page }) => {
  await page.goto("/saved?mock=ok");
  await page.getByRole("list", { name: "Saved screens" }).getByRole("button", { name: /Cash-rich small caps/ }).click();
  await page.goto("/metrics?mock=ok");
  await page.getByRole("link", { name: "Gross margin", exact: true }).first().click();
  await page.goto("/library?mock=ok");
  const recent = page.getByRole("list", { name: "Recently opened" }).getByRole("listitem");
  await expect(recent).toHaveCount(2);
  await expect(recent.first()).toContainText("Gross margin");
  await expect(recent.first()).toContainText("Metric");
  await expect(recent.last()).toContainText("Cash-rich small caps");
  await expect(recent.last()).toContainText("Saved screen");
  await expect(recent.first().getByRole("link")).toHaveAttribute("href", "/metrics#gross_margin");
});
