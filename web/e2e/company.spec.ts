import { expect, test } from "@playwright/test";

test("drawer: why it passed, flags, history, metrics by category, sources", async ({ page }) => {
  await page.goto("/?mock=ok");
  await page.getByRole("button", { name: "Presets" }).click();
  await page.getByRole("menuitem", { name: /Quality compounders/ }).click();
  await expect(page.getByRole("list", { name: /Sieve/ })).toContainText("ROIC ≥ 15.0%");
  await page.locator("tbody tr[data-index]").first().click();

  const drawer = page.getByRole("dialog");
  const why = drawer.getByRole("region", { name: "Why it passed" });
  await expect(why).toContainText("In the screen's universe");
  await expect(why).toContainText("ROIC ≥ 15.0%");
  await expect(why).toContainText(/Passed|Failed/);
  await expect(drawer.getByRole("region", { name: "Flags" })).toBeVisible();
  await expect(drawer.getByRole("region", { name: "History" }).getByRole("img").first()).toHaveAttribute("aria-label", /FY/);
  await expect(drawer.getByRole("region", { name: "Key metrics" })).toContainText("Profitability");

  const sources = drawer.getByRole("region", { name: "Sources" });
  await expect(sources).toContainText("0009999999-25-000001");
  await expect(sources.getByRole("link")).toHaveCount(0); // synthetic accessions are never linked
});

test("company page is shareable and keeps the screen for why-it-passed", async ({ page }) => {
  await page.goto("/?mock=ok");
  await page.getByRole("button", { name: "Presets" }).click();
  await page.getByRole("menuitem", { name: /Quality compounders/ }).click();
  await expect(page.getByRole("list", { name: /Sieve/ })).toContainText("ROIC ≥ 15.0%");
  const ticker = (await page.locator("tbody tr[data-index]").first().getByRole("rowheader").textContent())?.trim() ?? "";
  await page.locator("tbody tr[data-index]").first().click();
  await page.getByRole("link", { name: "Open the full company page" }).click();

  await expect(page).toHaveURL(new RegExp(`/company/${ticker}\\?s=`));
  await expect(page.getByRole("heading", { level: 1 })).toContainText(ticker);
  await expect(page.getByRole("region", { name: "Why it passed" })).toContainText("Gross margin ≥ 40.0%");
  await expect(page.getByRole("link", { name: /Back to Quality compounders/ })).toBeVisible();
});

test("unknown ticker shows the API's error", async ({ page }) => {
  await page.goto("/company/NOPE?mock=ok");
  await expect(page.getByRole("alert").filter({ hasText: "No company" })).toBeVisible();
});
