import { expect, test } from "@playwright/test";

// The research report (docs/design/HANDOFF.md §5, WT-45): a saved report read without a model,
// every figure with its source, contents rail, growth rings, and the way back to the detail page.

test("R on a company's detail page opens its report on the tree-rings photo", async ({ page }) => {
  await page.goto("/screener/SYN0001?mock=ok");
  await expect(page.getByRole("region", { name: "Flags", exact: true })).toBeVisible();
  await page.getByRole("heading", { level: 1 }).click();
  await page.keyboard.press("r");
  await expect(page).toHaveURL(/\/research\/SYN0001$/);
  await expect(page.getByRole("heading", { level: 1 })).toContainText("SYN0001");
  await expect(page.locator('[data-backdrop="research-rings"]')).toBeVisible();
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

test("revenue is drawn as rings with the same figures listed beside them", async ({ page }) => {
  await page.goto("/research/SYN0001?mock=ok");
  const rings = page.getByRole("figure", { name: "Revenue by fiscal year, as rings" });
  await expect(rings.locator("circle")).toHaveCount(5);
  await expect(rings.getByRole("listitem")).toHaveCount(5);
  await expect(rings.getByRole("listitem").first()).toContainText("to 2021-12-04");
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
