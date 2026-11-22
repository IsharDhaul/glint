import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

// Automated WCAG 2.1 A/AA checks (axe) on every page and the main overlays (one theme: light).
// Fails on serious and critical violations; minor/moderate are printed for review.

async function scan(page: Page, label: string) {
  const res = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
  const bad = res.violations.filter((v) => v.impact === "serious" || v.impact === "critical");
  const summary = bad.map((v) => `${v.id} (${v.impact}): ${v.help}\n  ${v.nodes.slice(0, 3).map((n) => n.target.join(" ")).join("\n  ")}`);
  expect(summary, `${label}\n${summary.join("\n")}`).toEqual([]);
}

{
  test.describe("light theme", () => {
    test("screener with a preset, drawer and picker", async ({ page }) => {
      test.setTimeout(60_000); // three full axe scans of a dense page
      await page.goto("/?mock=ok");
      await page.getByRole("button", { name: "Presets" }).click();
      await page.getByRole("menuitem", { name: /Quality compounders/ }).click();
      await expect(page.getByRole("list", { name: /Sieve/ })).toContainText("ROIC ≥ 15.0%");
      await page.getByRole("button", { name: "Expand ROIC" }).click();
      await expect(page.getByRole("figure", { name: /ROIC distribution/ })).toBeVisible();
      await scan(page, "screener");

      await page.locator("tbody tr[data-index]").first().click();
      await expect(page.getByRole("dialog").getByRole("region", { name: "History" })).toBeVisible();
      await scan(page, "drawer");
      await page.keyboard.press("Escape");

      await page.getByRole("button", { name: "Add filter" }).click();
      await expect(page.getByRole("dialog", { name: "Add a filter" })).toBeVisible();
      await scan(page, "metric picker");
    });

    for (const path of ["/presets", "/metrics", "/about", "/company/SYN0001", "/dev/kitchen-sink"]) {
      test(`page ${path}`, async ({ page }) => {
        await page.goto(`${path}?mock=ok`);
        await page.waitForLoadState("networkidle");
        await scan(page, path);
      });
    }
  });
}
