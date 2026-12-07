import { expect, test } from "@playwright/test";

// The Library (docs/design/HANDOFF.md §5, WT-51): four doors that say how much is behind them,
// and what was opened lately in this browser.

test("each door says what is behind it", async ({ page }) => {
  await page.goto("/library?mock=ok");
  const doors = page.getByRole("list", { name: "Library" }).getByRole("listitem");
  await expect(doors).toHaveCount(4);
  await expect(doors.nth(0)).toContainText("3 screens, 2 watchlists");
  await expect(doors.nth(1)).toContainText(/\d+ presets/);
  await expect(doors.nth(2)).toContainText(/\d+ metrics/);
  await expect(doors.nth(3)).toContainText("Methodology");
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
