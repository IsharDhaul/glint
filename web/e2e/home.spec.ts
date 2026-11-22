import { expect, test } from "@playwright/test";

test("screener layout: banner, as-of line, universe, sieve, results, drawer", async ({ page }) => {
  await page.goto("/?mock=ok");
  await expect(page.getByTestId("synthetic-banner")).toHaveText("Synthetic data: these are not real companies");
  await expect(page.getByText(/Filings as of .* ET\. Prices at the close of/)).toBeVisible();
  await expect(page.getByRole("list", { name: "Universe" })).toContainText("ex-SPACs/funds/shells/no-common");
  await expect(page.getByText(/excluded$/)).toBeVisible();
  await expect(page.getByRole("list", { name: /Sieve/ })).toContainText("Universe");

  const firstRow = page.locator("tbody tr").first();
  await expect(firstRow).toContainText("SYN");
  await firstRow.click();
  await expect(page.getByRole("dialog")).toContainText("Synthetic Co");
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog")).toBeHidden();
});

test("a preset loads its filters, sieve steps and ranking", async ({ page }) => {
  await page.goto("/?mock=ok");
  await page.getByRole("button", { name: "Presets" }).click();
  await page.getByRole("menuitem", { name: /Quality compounders/ }).click();
  await expect(page.getByRole("heading", { name: "Quality compounders" })).toBeVisible();
  await expect(page.getByRole("list", { name: /Sieve/ })).toContainText("ROIC ≥ 15.0%");
  await expect(page.getByRole("region", { name: "Ranked by" })).toContainText("ROIC");
  await expect(page.getByText(/Near misses/)).toBeVisible();
});

test("API down and no build show their states", async ({ page }) => {
  await page.goto("/?mock=down");
  await expect(page.getByRole("alert").filter({ hasText: "API unreachable" }).first()).toBeVisible();
  await page.goto("/?mock=nobuild");
  await expect(page.getByRole("alert").filter({ hasText: "glint refresh" }).first()).toBeVisible();
  await page.goto("/?mock=ok");
});
