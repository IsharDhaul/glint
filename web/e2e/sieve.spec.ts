import { expect, test } from "@playwright/test";

test.beforeEach(async ({ page }) => {
  await page.goto("/?mock=ok");
  await page.getByRole("button", { name: "Presets" }).click();
  await page.getByRole("menuitem", { name: /Quality compounders/ }).click();
  await expect(page.getByRole("list", { name: /Sieve/ }).getByRole("listitem")).toHaveCount(6); // universe + 5 filters
});

test("one binding step, universe exclusions, missing counts", async ({ page }) => {
  const sieve = page.getByRole("list", { name: /Sieve/ });
  await expect(sieve.getByRole("button", { name: /binding filter/ })).toHaveCount(1);
  await expect(sieve.getByRole("button", { name: /^Universe: .* outside the universe/ })).toBeVisible();
  await expect(sieve).toContainText("excluded");
  await expect(sieve).toContainText("missing");
  await expect(sieve.getByRole("button", { name: /final result/ })).toBeVisible();
});

test("clicking a filter tray focuses and highlights its card; the universe tray goes to the chips", async ({ page }) => {
  const sieve = page.getByRole("list", { name: /Sieve/ });
  await sieve.getByRole("button", { name: /^Gross margin ≥ 40\.0%/ }).click();
  await expect(page.locator("#filter-1")).toBeFocused();
  await sieve.getByRole("button", { name: /^Universe/ }).click();
  await expect(page.locator("#universe-chips")).toBeFocused();
});

test("labels come from format.ts (3 significant figures)", async ({ page }) => {
  await page.getByRole("button", { name: "Add filter" }).click();
  await page.getByRole("combobox", { name: "Search metrics" }).fill("market cap");
  await page.keyboard.press("Enter");
  await page.getByRole("combobox", { name: /Comparator for Market cap/ }).selectOption("gte");
  await page.getByRole("textbox", { name: "Market cap threshold" }).fill("1.5B");
  await expect(page.getByRole("list", { name: /Sieve/ })).toContainText("Market cap ≥ $1.50B");
});
