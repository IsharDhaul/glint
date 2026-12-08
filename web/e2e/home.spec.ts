import { expect, test } from "@playwright/test";

test("screener layout: banner, as-of line, universe, sieve, results, drawer", async ({ page }) => {
  await page.goto("/screener?mock=ok");
  await expect(page.getByTestId("synthetic-banner")).toHaveText("Synthetic data: these are not real companies");
  await expect(page.getByText(/Filings as of .* ET\. Prices at the close of/)).toBeVisible();
  // The universe sits behind one control; the excluded count is always visible beside it.
  await expect(page.getByText(/^\d+ excluded$/)).toBeVisible();
  await page.getByRole("button", { name: /^Universe \d+ rules/ }).click();
  const rules = page.getByRole("list", { name: "Universe" });
  await expect(rules).toContainText("Operating companies only");
  await expect(rules).toContainText("Trades at least $1M a day");
  await expect(rules.getByRole("img", { name: /^Locked: Glint only screens companies whose filings include XBRL/ })).toBeVisible();
  await rules.getByRole("button", { name: "Remove universe rule: Trades at least $1M a day" }).click();
  await expect(rules).not.toContainText("Trades at least");
  await page.keyboard.press("Escape");
  await expect(rules).toBeHidden();
  await expect(page.getByRole("list", { name: /Sieve/ })).toContainText("Universe");

  const firstRow = page.locator("tbody tr").first();
  await expect(firstRow).toContainText("SYN");
  await firstRow.click();
  await expect(page.getByRole("dialog")).toContainText("Synthetic Co");
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog")).toBeHidden();
});

test("the universe panel splits the excluded count by rule, and the parts add up (principle 6)", async ({ page }) => {
  await page.goto("/screener?mock=ok");
  const total = page.getByText(/^[\d,]+ excluded$/);
  await expect(total).toBeVisible();
  const excluded = Number((await total.textContent())!.replace(/\D/g, ""));
  await page.getByRole("button", { name: /^Universe \d+ rules/ }).click();
  const rules = page.getByRole("list", { name: "Universe" });
  const counts = rules.locator("[data-removed-by]");
  await expect(counts.first()).toHaveText(/^[\d,]+ left out$/);
  await expect(rules.locator('[data-removed-by="exchanges"]')).toBeVisible();
  // The scope line is not a rule the API counts.
  await expect(rules.getByRole("listitem").filter({ hasText: "US companies that file with the SEC" }).locator("[data-removed-by]")).toHaveCount(0);
  const parts = (await counts.allTextContents()).map((t) => Number(t.replace(/\D/g, "")));
  expect(parts.reduce((a, b) => a + b, 0)).toBe(excluded);
  await expect(page.locator("#universe-chips + p")).toContainText("counted under the first rule it fails");
});

test("a preset loads its filters, sieve steps and ranking", async ({ page }) => {
  await page.goto("/screener?mock=ok");
  await page.getByRole("button", { name: "Presets" }).click();
  await page.getByRole("menuitem", { name: /Quality compounders/ }).click();
  await expect(page.getByRole("heading", { name: "Quality compounders" })).toBeVisible();
  await expect(page.getByRole("list", { name: /Sieve/ })).toContainText("ROIC ≥ 15.0%");
  await expect(page.getByRole("region", { name: "Ranked by" })).toContainText("ROIC");
  await expect(page.getByText(/Near misses/)).toBeVisible();
});

test("API down and no build show their states", async ({ page }) => {
  await page.goto("/screener?mock=down");
  await expect(page.getByRole("alert").filter({ hasText: "Can't reach the Glint API" }).first()).toBeVisible();
  await page.goto("/screener?mock=nobuild");
  await expect(page.getByRole("alert").filter({ hasText: "glint refresh" }).first()).toBeVisible();
  await page.goto("/screener?mock=ok");
});
