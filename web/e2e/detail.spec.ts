import { expect, test } from "@playwright/test";

// The screener's company detail (docs/design/HANDOFF.md §5, WT-44; the Detail artboard, WT-62):
// the header on the sky with the price and market cap in it, a verdict sentence and one tile per
// filter when opened from a screen, the price chart against SPY, and the next-step bar.

async function openFromScreen(page: import("@playwright/test").Page) {
  await page.goto("/screener?mock=ok&preset=cash-rich-smallcaps");
  // The default screen's rows render first and the preset loads after them: wait for its filter
  // and a settled table, or the click can land on a row of the default screen.
  await expect(page.getByRole("group", { name: /^Filter: Cash \/ market cap/ }).first()).toBeVisible();
  await expect(page.locator("main[aria-busy]")).toHaveAttribute("aria-busy", "false");
  await page.locator("tbody tr[data-index]").first().click();
  await page.getByRole("link", { name: "Full page" }).click();
  await expect(page).toHaveURL(/\/screener\/SYN(?:\d{4}|[QW])\?s=/);
}

test("opened from a screen: a verdict sentence and one tile per filter", async ({ page }) => {
  await openFromScreen(page);
  await expect(page.locator("[data-verdict]")).toHaveText(/^Passes all \d+ of Cash-rich small caps's filters\.$/);
  const check = page.getByRole("region", { name: "Screen check" });
  await expect(check.getByRole("listitem").filter({ hasText: "Cash / market cap ≥ 30.0%" })).toBeVisible();
  await expect(check.getByRole("listitem").filter({ hasText: "FCF margin > 0.0%" })).toBeVisible();
  await expect(page.getByRole("link", { name: /Back to Cash-rich small caps/ }).first()).toBeVisible();
});

test("opened on its own: no verdict, the header on the sky with the price and market cap in it, sections as cards", async ({ page }) => {
  await page.goto("/screener/SYN0001?mock=ok");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("SYN0001 Synthetic Co 0001");
  const header = page.locator('[data-backdrop="screener"]');
  await expect(header).toBeVisible();
  // The Detail artboard: price and market cap sit in the header, at the right of the name.
  await expect(header.getByRole("term")).toHaveText(["Price", "Market cap"]);
  await expect(header.getByRole("definition")).toHaveText(["$27.94", "$1.53B"]);
  await expect(page.getByRole("region", { name: "Key metrics" }).getByRole("definition")).toHaveCount(5);
  await expect(page.locator("[data-verdict]")).toHaveCount(0);
  for (const name of ["Flags", "Price", "History", "All metrics", "Company details", "Sources"]) await expect(page.getByRole("region", { name, exact: true })).toBeVisible();
});

test("the price chart draws the build's closes against SPY and says prices are tier 2", async ({ page }) => {
  await page.goto("/screener/SYN0001?mock=ok");
  const price = page.getByRole("region", { name: "Price", exact: true });
  await expect(price.locator("[data-price-panes]")).toHaveAttribute("data-ready", "true");
  await expect(price).toContainText("a labelled second tier");
  await expect(price).toContainText(/\d+ sessions to 2026-01-01\. Closes are unadjusted\./);
});

test("a company without prices in the build says so instead of drawing a chart", async ({ page }) => {
  await page.goto("/screener/SYN0186?mock=ok");
  const price = page.getByRole("region", { name: "Price", exact: true });
  await expect(price).toContainText("This build has no daily prices for SYN0186, so there is no chart.");
  await expect(price.locator("[data-price-panes]")).toHaveCount(0);
});

test("next steps: C pins the company for comparison in the screener", async ({ page }) => {
  await page.goto("/screener/SYN0001?mock=ok");
  const bar = page.getByRole("navigation", { name: "Next steps" });
  await expect(bar.getByRole("link", { name: /Compare in the screener/ })).toHaveAttribute("href", "/screener?c=SYN0001");
  await expect(bar.getByRole("link", { name: /Open research report/ })).toHaveAttribute("href", "/research/SYN0001");
  // The company's sections come from data loaded in the browser: once one is there the page is
  // interactive (a key pressed before that is lost, as on any page still loading).
  await expect(page.getByRole("region", { name: "Flags", exact: true })).toBeVisible();
  await page.getByRole("heading", { level: 1 }).click();
  await page.keyboard.press("c");
  await expect(page).toHaveURL(/\/screener\?c=SYN0001/);
});
