import { readdirSync } from "node:fs";

import { expect, test } from "@playwright/test";

// Mock mode serves config/presets/*.json, so the gallery shows one card per file.
const PRESET_COUNT = readdirSync(new URL("../../config/presets/", import.meta.url)).filter((f) => f.endsWith(".json")).length;

test("presets gallery: a card per preset, and Open loads it in the screener", async ({ page }) => {
  await page.goto("/presets?mock=ok");
  const cards = page.getByRole("article");
  await expect(cards).toHaveCount(PRESET_COUNT);
  const qc = cards.filter({ has: page.getByRole("heading", { name: "Quality compounders" }) });
  await expect(qc).toContainText("ROIC ≥ 15.0%");
  await expect(qc).toContainText("Source:");
  await qc.getByText("How to read it").click();
  await expect(qc).toContainText("misses");
  await qc.getByRole("link", { name: /Open Quality compounders/ }).click();
  await expect(page).toHaveURL(/\/\?s=/);
  await expect(page.getByRole("heading", { name: "Quality compounders" })).toBeVisible();
  await expect(page.getByRole("list", { name: /Sieve/ })).toContainText("Gross margin ≥ 40.0%");
});

test("metric dictionary: search, category tabs, anchors", async ({ page }) => {
  await page.goto("/metrics?mock=ok");
  await expect(page.getByRole("article").first()).toBeVisible();
  const total = await page.getByRole("article").count();
  await page.getByRole("searchbox", { name: "Search metrics" }).fill("roic");
  await expect(page.getByRole("article", { name: "ROIC" })).toBeVisible();
  expect(await page.getByRole("article").count()).toBeLessThan(total);
  await page.getByRole("searchbox", { name: "Search metrics" }).fill("");
  await page.getByRole("tab", { name: "Valuation" }).click();
  await expect(page.getByRole("tab", { name: "Valuation" })).toHaveAttribute("aria-selected", "true");
  for (const t of await page.getByRole("article").allTextContents()) expect(t).toContain("Valuation");
  await expect(page.getByRole("article", { name: "P/E (TTM)" })).toContainText("Not meaningful (n/m) for");

  await page.goto("/metrics?mock=ok#gross_margin");
  await expect(page.locator("#gross_margin")).toBeInViewport();
});

test("about page states the principles and the disclaimer", async ({ page }) => {
  await page.goto("/about?mock=ok");
  await expect(page.getByRole("heading", { name: "About Glint" })).toBeVisible();
  await expect(page.getByText("Not investment advice.").first()).toBeVisible();
  await expect(page.getByRole("region", { name: "Survivorship and look-ahead" })).toContainText("no backtests");
});

test("no horizontal page scroll at 390 px on any page", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 800 });
  for (const path of ["/", "/presets", "/metrics", "/about", "/company/SYN0001"]) {
    await page.goto(`${path}?mock=ok`);
    await page.waitForLoadState("networkidle");
    const width = await page.evaluate(() => document.documentElement.scrollWidth);
    expect(width, path).toBeLessThanOrEqual(390);
  }
});
