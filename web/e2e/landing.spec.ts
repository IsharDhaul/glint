import { expect, test } from "@playwright/test";

// Home (docs/design/HANDOFF.md §5, WT-42): the positioning, the way into each module, labelled
// samples, and four real figures from the build.

test("the headline, the two ways in, and paper money stated once at the top", async ({ page }) => {
  await page.goto("/?mock=ok");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Your personal agentic hedge fund");
  const main = page.getByRole("main");
  await expect(main.getByRole("link", { name: "Open your fund" }).first()).toHaveAttribute("href", "/fund");
  await expect(main.getByRole("link", { name: "Run a screen" }).first()).toHaveAttribute("href", "/screener");
  await expect(main).toContainText("Runs on paper money today. Real capital is on the roadmap.");
});

test("every sample panel is labelled Illustrative; the only real figures come from the build", async ({ page }) => {
  await page.goto("/?mock=ok");
  // The hero debate and the five steps' panels.
  await expect(page.getByRole("main").locator('[data-provenance="illustrative"]')).toHaveCount(6);
  const roots = page.getByRole("list", { name: "From this build" });
  await expect(roots.getByRole("listitem").filter({ hasText: "Companies in this build" })).toContainText("300");
  await expect(roots.getByRole("listitem").filter({ hasText: "Metrics, each with its formula" })).toContainText("71");
  await expect(roots.getByRole("listitem").filter({ hasText: "Prices at the close of" })).toContainText("2026-01-01");
  await expect(page.getByRole("main").locator('[data-provenance="real"]')).toHaveCount(1);
});

test("the five steps are in order and each links to its page; the photos cover the forest", async ({ page }) => {
  await page.goto("/?mock=ok");
  const steps = page.getByRole("region", { name: "From the whole market to one decision" }).getByRole("list").first().locator("> li");
  await expect(steps.getByRole("heading", { level: 3 })).toHaveText(["Screen", "Research", "Pitch", "Debate", "Fund"]);
  await expect(steps.nth(0).getByRole("link")).toHaveAttribute("href", "/screener");
  await expect(steps.nth(4).getByRole("link")).toHaveAttribute("href", "/fund");
  expect(await page.locator("main [data-forest]").count()).toBeGreaterThanOrEqual(12);
});

test("an old screener link still opens the screener; the wordmark comes home", async ({ page }) => {
  await page.goto("/screener?mock=ok");
  await page.getByRole("banner").getByRole("link", { name: "Glint, home" }).click();
  await expect(page).toHaveURL(/\/(\?mock=ok)?$/);
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Your personal agentic hedge fund");
});

test.describe("reduced motion", () => {
  test.use({ reducedMotion: "reduce" });
  test("the hero debate shows its last step and has no replay control", async ({ page }) => {
    await page.goto("/?mock=ok");
    await expect(page.getByText("Approve, resize or reject. Nothing is ordered until you decide.")).toBeVisible();
    await expect(page.getByRole("main").getByRole("button", { name: /Pause|Play|Replay/ })).toHaveCount(0);
  });
});

test("phones: no sideways scroll", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/?mock=ok");
  await page.waitForLoadState("networkidle");
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
});
