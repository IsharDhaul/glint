import { expect, test } from "@playwright/test";

// The annual report (docs/design/HANDOFF.md §5, WT-45): a real 10-K in its own words, from what
// matters most down to the fine print, with water between the parts. No model, no fetching.

const URL = "/research/AAPL/filing?mock=ok";

test("the header says whose filing it is and that it is real", async ({ page }) => {
  await page.goto(URL);
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Apple Inc., annual report");
  await expect(page.getByRole("main").locator('[data-provenance="real"]')).toContainText("Apple Inc.'s 10-K, from SEC EDGAR");
  await expect(page.getByRole("main")).toContainText("Form 10-K for the year to 2026-09-26");
  await expect(page.locator('[data-backdrop="filing-falls"]')).toBeVisible();
});

test("the parts run from the business down to the source, in the filing's own words", async ({ page }) => {
  await page.goto(URL);
  await expect(page.getByRole("main").getByRole("heading", { level: 2 })).toHaveText([
    "What it does",
    "Who it depends on",
    "Dates to watch",
    "What could go wrong",
    "Words worth a second look",
    "Where the words are",
    "The source",
  ]);
  const does = page.getByRole("region", { name: "What it does" });
  await expect(does.getByRole("blockquote")).toHaveText(
    "The Company designs, manufactures and markets smartphones, personal computers, tablets, wearables and accessories, and sells a variety of related services.",
  );
  await expect(does).toContainText("Item 1. Business");
  // The percentages the reader found are marked inside the sentence.
  const depends = page.getByRole("region", { name: "Who it depends on" });
  await expect(depends.locator("mark")).toHaveText(["10%", "13%", "12%"]);
  await expect(page.getByRole("region", { name: "Dates to watch" }).locator("mark").first()).toHaveText("December 31, 2027");
});

test("risks keep the filing's groups; keywords say where they were found and what wasn't", async ({ page }) => {
  await page.goto(URL);
  const risks = page.getByRole("region", { name: "What could go wrong" });
  await expect(risks.getByRole("heading", { level: 3 }).first()).toHaveText("Macroeconomic and Industry Risks");
  await expect(risks).toContainText("The Company’s operations and performance depend significantly on global and regional economic conditions.");
  const words = page.getByRole("region", { name: "Words worth a second look" });
  const litigation = words.getByRole("listitem").filter({ hasText: "litigation" });
  await expect(litigation).toContainText("25");
  await expect(litigation).toContainText("Item 1A. Risk Factors: 22");
  await expect(words).toContainText(/Searched for and not found: .*going concern/);
  await expect(page.getByRole("region", { name: "Where the words are" }).getByRole("listitem")).toHaveCount(23);
});

test("the source links to EDGAR and says no model was used", async ({ page }) => {
  await page.goto(URL);
  const source = page.getByRole("region", { name: "The source" });
  await expect(source).toContainText("Accession 0000320193-26-000026.");
  await expect(source).toContainText("no model was used");
  await expect(source.getByRole("link", { name: /Open the filing on SEC EDGAR/ })).toHaveAttribute("href", /^https:\/\/www\.sec\.gov\/Archives\/edgar\/data\/320193\//);
  expect(await page.locator('main [data-backdrop^="filing-"]').count()).toBe(5);
});

test("a synthetic company says it has no filings and points to the real sample; the report links here", async ({ page }) => {
  await page.goto("/research/SYN0001?mock=ok");
  await page.getByRole("navigation", { name: "Next steps" }).getByRole("link", { name: "Annual report" }).click();
  await expect(page).toHaveURL(/\/research\/SYN0001\/filing/);
  const none = page.getByRole("region", { name: "No filing to show" });
  await expect(none).toContainText("SYN0001 is a synthetic company, so it has no filings.");
  await expect(none).toContainText("Opening this page never downloads anything.");
  await none.getByRole("link", { name: /Apple's 10-K/ }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Apple Inc., annual report");
});

test("phones: no sideways scroll", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto(URL);
  await expect(page.getByRole("region", { name: "What it does" })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
});
