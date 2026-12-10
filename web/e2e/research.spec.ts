import { expect, test } from "@playwright/test";

// The research report (docs/design/HANDOFF.md §5, WT-45; the constellation is WT-62): a saved
// report read without a model, every figure with its source, contents rail, revenue by fiscal
// year as a constellation, and the way back to the detail page.

test("R on a company's detail page opens its report", async ({ page }) => {
  await page.goto("/screener/SYN0001?mock=ok");
  await expect(page.getByRole("region", { name: "Flags", exact: true })).toBeVisible();
  await page.getByRole("heading", { level: 1 }).click();
  await page.keyboard.press("r");
  await expect(page).toHaveURL(/\/research\/SYN0001$/);
  await expect(page.getByRole("heading", { level: 1 })).toContainText("SYN0001");
  await expect(page.locator('[data-backdrop="research"]')).toBeVisible();
});

test("a plain report says why it has no narrative and shows every figure with its source", async ({ page }) => {
  await page.goto("/research/SYN0001?mock=ok");
  const plain = page.getByRole("note").filter({ hasText: "Plain view." }); // the valuation panel has notes of its own
  await expect(plain).toContainText("only the narrative is missing");
  const key = page.getByRole("list", { name: "Key figures" });
  await expect(key.getByRole("listitem")).toHaveCount(4);
  await expect(key).toContainText("$1.53B");
  const numbers = page.getByRole("region", { name: "The numbers" });
  const gross = numbers.getByRole("listitem").filter({ hasText: "Gross margin" }).first();
  await expect(gross).toContainText("64.4%");
  await expect(gross).toContainText("Glint metric, trailing twelve months");
  await expect(page.getByRole("complementary", { name: "About this report" })).toContainText("71 sourced figures");
  // A DCF assumption is labelled as a choice (principle 10).
  await expect(page.getByRole("region", { name: "Valuation" }).getByRole("listitem").filter({ hasText: "DCF assumption: growth" })).toContainText("A choice, not a fact");
});

test("revenue is a constellation: one star per fiscal year, and every star's figures are the table's", async ({ page }) => {
  await page.goto("/research/SYN0001?mock=ok");
  const figure = page.locator("figure[data-constellation]");
  const stars = figure.locator("path[data-star]");
  await expect(stars).toHaveCount(10); // the build keeps ten fiscal years of history
  await expect(figure.locator("tbody tr")).toHaveCount(10);

  // Each star says its year, revenue and growth; the table's row for that year says the same.
  const centres: { x: number; y: number }[] = [];
  for (const star of await stars.all()) {
    const year = await star.getAttribute("data-star");
    const cells = (await figure.locator(`tr[data-year="${year}"]`).locator("th, td").allTextContents()).map((t) => t.trim());
    const growth = cells[2]!.startsWith("—") ? "no growth figure" : cells[2]; // a dash carries its reason in a tooltip
    expect(await star.locator("title").textContent()).toBe(`${cells[0]}: ${cells[1]}, ${growth}`);
    const box = (await star.boundingBox())!;
    centres.push({ x: box.x + box.width / 2, y: box.y + box.height / 2 });
  }
  // Left to right by year; this company's revenue rose every year, so each star is higher than the last.
  for (let i = 1; i < centres.length; i++) {
    expect(centres[i]!.x).toBeGreaterThan(centres[i - 1]!.x);
    expect(centres[i]!.y).toBeLessThan(centres[i - 1]!.y);
  }
  // The latest year carries its label. The oldest has no year before it, so no growth figure: a dash, never a number.
  // A year is named by the day it ended (the API's own date), never by a made-up fiscal-year label.
  await expect(figure.locator("svg text").last()).toHaveText("2025-12-03");
  await expect(figure.locator('tr[data-year="2016-12-05"] td').last()).toContainText("—");
  await expect(figure.locator('tr[data-year="2025-12-03"]')).toHaveText(/Year to 2025-12-03\s*\$598M\s*\+14\.4%/);
  // The report's own revenue figures for the same years agree with the table.
  await expect(page.getByRole("region", { name: "The numbers" })).toContainText("2025 $598M");
  await expect(figure.getByRole("img")).toHaveAccessibleName(/constellation of 10 stars, one per fiscal year, from the year ended 2016-12-05 to the year ended 2025-12-03/);
});

test("a company with no revenue history says why there is no chart, instead of leaving a hole", async ({ page }) => {
  await page.goto("/research/SYN0010?mock=ok");
  await expect(page.locator('[data-constellation="none"]')).toHaveText(/This build keeps no fiscal years of revenue history for SYN0010/);
  await expect(page.locator("figure[data-constellation]")).toHaveCount(0);
});

test("contents jump to a section; a ticker with no report says how to write one", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/research/SYN0001?mock=ok");
  await page.getByRole("navigation", { name: "Contents" }).getByRole("link", { name: "Valuation" }).click();
  await expect(page).toHaveURL(/#valuation$/);
  await expect(page.getByRole("heading", { level: 2, name: "Valuation" })).toBeInViewport();

  await page.goto("/research/SYN0186?mock=ok");
  await expect(page.getByRole("main")).toContainText("No research report for SYN0186 yet");
  await expect(page.getByRole("main")).toContainText("Opening this page never starts a model.");
});

test("a company with no report offers the plain one, free, and says a model is never started by the page", async ({ page }) => {
  await page.goto("/research/SYN0100?mock=ok");
  const empty = page.getByRole("main");
  await expect(empty.getByText("No research report for SYN0100 yet")).toBeVisible();
  await expect(empty).toContainText("It uses no model and costs nothing.");
  await empty.getByRole("button", { name: "Make the plain report" }).click();
  // Mock mode can't make one: the engine's refusal is shown, in its own words.
  await expect(empty.getByRole("alert")).toContainText("Mock mode can't make a report");
});
