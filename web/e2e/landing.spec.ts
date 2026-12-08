import { expect, test } from "@playwright/test";

// Home (docs/design/HANDOFF.md §5, WT-42): the positioning, the way into each module, labelled
// samples, and four real figures from the build.

// The call sample shows only while NEXT_PUBLIC_GLINT_CALLS=1 (WT-61).
const CALLS = process.env.NEXT_PUBLIC_GLINT_CALLS === "1";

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
  // The hero debate, the five steps' panels and (with its flag on) the call sample.
  await expect(page.getByRole("main").locator('[data-provenance="illustrative"]')).toHaveCount(CALLS ? 7 : 6);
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

test("the Screen sample plays when reached and answers the slider with real counts over its sample", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/?mock=ok");
  const step = page.getByRole("region", { name: "From the whole market to one decision" }).getByRole("list").first().locator("> li").first();
  const trays = step.locator("ol > li");
  await step.getByRole("slider", { name: "ROIC at least" }).scrollIntoViewIfNeeded();
  await expect(trays.nth(0)).toContainText("60");
  // Once seen, the filters apply and the counts settle below the universe.
  await expect(trays.nth(1)).toContainText("ROIC at least 15.0%");
  await expect.poll(async () => Number((await trays.nth(1).locator(".sr-only").innerText()).trim())).toBeLessThan(60);
  const before = Number(await trays.nth(1).locator(".sr-only").innerText());
  const slider = step.getByRole("slider", { name: "ROIC at least" });
  await slider.focus();
  for (let i = 0; i < 10; i++) await page.keyboard.press("ArrowRight");
  await expect(trays.nth(1)).toContainText("ROIC at least 25.0%");
  await expect(slider).toHaveAttribute("aria-valuetext", "25.0%");
  const after = Number(await trays.nth(1).locator(".sr-only").innerText());
  expect(after).toBeLessThan(before);
  // The second filter can only narrow the first.
  expect(Number(await trays.nth(2).locator(".sr-only").innerText())).toBeLessThanOrEqual(after);
});

test("the call sample moves its fog when the word list changes", async ({ page }) => {
  test.skip(!CALLS, "the call reader is hidden (WT-61)");
  await page.goto("/?mock=ok");
  const band = page.getByRole("region", { name: "Hear what management didn't quite say" });
  await expect(band.getByRole("status")).toHaveText("6 hedging words from management");
  await band.getByRole("radio", { name: "Positive" }).click();
  await expect(band.getByRole("status")).toHaveText("8 positive words from management");
});

test("a step's photo is shared with the page it opens", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.addInitScript(() => {
    const w = window as unknown as { __vt: number };
    w.__vt = 0;
    const start = document.startViewTransition?.bind(document);
    if (start) document.startViewTransition = ((...a: Parameters<typeof start>) => (w.__vt++, start(...a))) as typeof document.startViewTransition;
  });
  await page.goto("/?mock=ok");
  await page.getByRole("region", { name: "From the whole market to one decision" }).getByRole("link", { name: "Open your fund" }).click();
  await expect(page).toHaveURL(/\/fund/);
  await expect(page.locator('main [data-forest="fund-canopy"]')).toBeVisible(); // Home's step 5 and the fund share it (WT-52)
  expect(await page.evaluate(() => (window as unknown as { __vt: number }).__vt)).toBeGreaterThan(0);
});

test.describe("reduced motion", () => {
  test.use({ reducedMotion: "reduce" });
  test("samples show their final state: gauges filled, rows present, nothing waiting to arrive", async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto("/?mock=ok");
    const steps = page.getByRole("region", { name: "From the whole market to one decision" }).getByRole("list").first().locator("> li");
    await steps.nth(3).scrollIntoViewIfNeeded();
    await expect(steps.nth(3)).toContainText("34.1% of a 35.0% limit");
    await steps.nth(1).scrollIntoViewIfNeeded();
    await expect(steps.nth(1).getByText("Operating margin")).toBeVisible();
    expect(await page.locator(".forest-drift").evaluate((el) => getComputedStyle(el).animationName)).toBe("none");
  });
});
