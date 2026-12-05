import { test, type Page } from "@playwright/test";
import path from "node:path";

// Before-and-after screenshots for the explore/ §1 audit (WT-27). Not a test: it only runs with
// GLINT_SHOTS=before|after and writes docs/decisions/WT-27/<set>/<name>.png. Same steps both times.
const SET = process.env.GLINT_SHOTS;
test.skip(!SET, "screenshots only: GLINT_SHOTS=before|after npx playwright test e2e/audit-shots.spec.ts");

const out = (name: string) => path.join(process.cwd(), "..", "docs", "decisions", "WT-27", SET ?? "none", `${name}.png`);
const settle = (page: Page) => page.waitForLoadState("networkidle").then(() => page.waitForTimeout(500));

async function preset(page: Page, name: RegExp) {
  await page.getByRole("button", { name: "Presets" }).click();
  await page.getByRole("menuitem", { name }).click();
  await settle(page);
}

for (const theme of ["night", "assay"] as const) {
  test.describe(theme, () => {
    test.beforeEach(async ({ page }) => {
      await page.addInitScript((t) => localStorage.setItem("glint.theme", t), theme);
      await page.setViewportSize({ width: 1440, height: 900 });
    });

    test("screener", async ({ page }) => {
      await page.goto("/screener?mock=ok");
      await preset(page, /Quality compounders/);
      await page.screenshot({ path: out(`screener-${theme}`) });
    });

    test("tooltip", async ({ page }) => {
      await page.goto("/screener?mock=ok");
      await preset(page, /Quality compounders/);
      const tip = page.locator("tbody tr[data-index]").first().locator('[role="img"], button').filter({ hasText: "" }).first();
      await page.locator("thead").getByRole("img").first().hover().catch(() => tip.hover());
      await page.waitForTimeout(600);
      await page.screenshot({ path: out(`tooltip-${theme}`) });
    });

    test("zero-results", async ({ page }) => {
      await page.goto("/screener?mock=ok");
      await preset(page, /Quality compounders/);
      await page.getByRole("textbox", { name: "Gross margin threshold" }).fill("900");
      await settle(page);
      await page.screenshot({ path: out(`zero-results-${theme}`), fullPage: true });
    });

    test("company", async ({ page }) => {
      await page.goto("/company/SYN0001?mock=ok");
      await settle(page);
      await page.screenshot({ path: out(`company-${theme}`) });
      await page.screenshot({ path: out(`company-full-${theme}`), fullPage: true });
    });

    test("palette", async ({ page }) => {
      await page.goto("/screener?mock=ok");
      await settle(page);
      await page.keyboard.press("/");
      await page.keyboard.type("syn00");
      await settle(page);
      await page.screenshot({ path: out(`palette-${theme}`) });
    });

    test("phone", async ({ page }) => {
      await page.setViewportSize({ width: 390, height: 844 });
      await page.goto("/screener?mock=ok");
      await preset(page, /Quality compounders/);
      await page.screenshot({ path: out(`phone-${theme}`) });
    });
  });
}
