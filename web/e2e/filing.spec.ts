import { expect, test } from "@playwright/test";

// The annual report (docs/design/HANDOFF.md §5, WT-45; plain labels and no photo bands, WT-62): a
// real 10-K in its own words, from what matters most down to the fine print. No model, no fetching.

const URL = "/research/AAPL/filing?mock=ok";

test("the header says whose filing it is and that it is real", async ({ page }) => {
  await page.goto(URL);
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Apple Inc. annual report");
  await expect(page.getByRole("main").locator('[data-provenance="real"]')).toContainText("Apple Inc.'s 10-K, from SEC EDGAR");
  await expect(page.getByRole("main")).toContainText("Form 10-K for the year to 2026-09-26");
  await expect(page.locator('[data-backdrop="filing"]')).toBeVisible();
});

test("the parts run from the business down to the fine print, under one-word labels, in the filing's own words", async ({ page }) => {
  await page.goto(URL);
  await expect(page.getByRole("main").getByRole("heading", { level: 2 })).toHaveText(["Business", "Revenue", "Dates", "Risks", "Words", "Sections", "Details"]);
  const business = page.getByRole("region", { name: "Business" });
  await expect(business.getByRole("blockquote")).toHaveText(
    "The Company designs, manufactures and markets smartphones, personal computers, tablets, wearables and accessories, and sells a variety of related services.",
  );
  await expect(business).toContainText("Item 1. Business");
  // The percentages the reader found are marked inside the sentence.
  const revenue = page.getByRole("region", { name: "Revenue" });
  await expect(revenue.locator("mark")).toHaveText(["10%", "13%", "12%"]);
  await expect(page.getByRole("region", { name: "Dates" }).locator("mark").first()).toHaveText("December 31, 2027");
});

test("the opening line is a title; every other quotation reads in the body face", async ({ page }) => {
  await page.goto(URL);
  const family = (el: Element) => getComputedStyle(el).fontFamily;
  const lead = await page.getByRole("region", { name: "Business" }).getByRole("blockquote").evaluate(family);
  const quote = await page.getByRole("region", { name: "Revenue" }).getByRole("blockquote").first().evaluate(family);
  expect(lead).toContain("Schibsted Grotesk");
  expect(quote).toContain("Atkinson Hyperlegible Next");
});

test("risks keep the filing's groups; keywords say where they were found and what wasn't", async ({ page }) => {
  await page.goto(URL);
  const risks = page.getByRole("region", { name: "Risks" });
  await expect(risks.getByRole("heading", { level: 3 }).first()).toHaveText("Macroeconomic and Industry Risks");
  await expect(risks).toContainText("The Company’s operations and performance depend significantly on global and regional economic conditions.");
  const words = page.getByRole("region", { name: "Words" });
  const litigation = words.getByRole("listitem").filter({ hasText: "litigation" });
  await expect(litigation).toContainText("25");
  await expect(litigation).toContainText("Item 1A. Risk Factors: 22");
  await expect(words).toContainText(/Searched for and not found: .*going concern/);
  await expect(page.getByRole("region", { name: "Sections" }).getByRole("listitem")).toHaveCount(23);
});

test("the fine print gives the accession, links to EDGAR and says no model was used; no photo bands are left", async ({ page }) => {
  await page.goto(URL);
  const details = page.getByRole("region", { name: "Details" });
  await expect(details.getByRole("heading", { level: 3 })).toHaveText("The fine print");
  await expect(details).toContainText("0000320193-26-000026");
  await expect(details).toContainText("no model was used");
  await expect(details.getByRole("link", { name: /Open the filing on SEC EDGAR/ })).toHaveAttribute("href", /^https:\/\/www\.sec\.gov\/Archives\/edgar\/data\/320193\//);
  // Only the header band is left: the strips and bands between the parts are gone.
  expect(await page.locator("main [data-backdrop]").count()).toBe(1);
});

test("the header's actions go to the research report and to EDGAR", async ({ page }) => {
  await page.goto(URL);
  const header = page.locator("[data-backdrop='filing']");
  await expect(header.getByRole("link", { name: "Open research report" })).toHaveAttribute("href", "/research/AAPL");
  await expect(header.getByRole("link", { name: /Open on EDGAR/ })).toHaveAttribute("href", /^https:\/\/www\.sec\.gov\//);
  await expect(header.getByRole("button", { name: /Add to watchlist/ })).toBeVisible();
});

test("a synthetic company says it has no filings and points to the real sample; the report links here", async ({ page }) => {
  await page.goto("/research/SYN0001?mock=ok");
  await page.getByRole("navigation", { name: "Next steps" }).getByRole("link", { name: "Annual report" }).click();
  await expect(page).toHaveURL(/\/research\/SYN0001\/filing/);
  // With no filing to name the company, the title takes the build's name for it, not the bare ticker.
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Synthetic Co 0001 annual report");
  const none = page.getByRole("region", { name: "No filing to show" });
  await expect(none).toContainText("SYN0001 is a synthetic company, so it has no filings.");
  await expect(none).toContainText("Opening this page never downloads anything.");
  await none.getByRole("link", { name: /Apple's 10-K/ }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Apple Inc. annual report");
});

test("phones: no sideways scroll", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto(URL);
  await expect(page.getByRole("region", { name: "Business" })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
});
