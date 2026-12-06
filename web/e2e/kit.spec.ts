import { expect, test, type Page } from "@playwright/test";

// WT-23's component kit on the kitchen sink, drawn once per theme side by side.

test.use({ viewport: { width: 1440, height: 900 } });

const column = (page: Page, theme: "night" | "assay") => page.locator(`[data-kit-column="${theme}"]`);

test("the kit is drawn in both themes, each column re-themed", async ({ page }) => {
  await page.goto("/dev/kitchen-sink?mock=ok");
  const night = column(page, "night");
  const assay = column(page, "assay");
  await expect(night).toBeVisible();
  await expect(assay).toBeVisible();
  const bg = (l: typeof night) => l.evaluate((el) => getComputedStyle(el).backgroundColor);
  expect(await bg(night)).not.toBe(await bg(assay));
  for (const c of [night, assay]) {
    for (const kind of ["real", "illustrative", "fictional"]) await expect(c.locator(`[data-provenance="${kind}"]`).first()).toBeVisible();
    for (const name of ["Panel", "Table", "Tabs", "Popover", "Count tick", "Skeletons"]) await expect(c.getByRole("heading", { name, exact: true })).toBeVisible();
    await expect(c.getByText("No positions yet")).toBeVisible();
    await expect(c.getByRole("alert")).toContainText("Prices didn't load.");
  }
});

test("one popover at a time; a portalled popover keeps its column's theme", async ({ page }) => {
  await page.goto("/dev/kitchen-sink?mock=ok");
  const assay = column(page, "assay");
  await assay.getByRole("button", { name: "Click popover" }).click();
  const dialog = page.getByRole("dialog").filter({ hasText: "Opening another closes this one." });
  await expect(dialog).toBeVisible();
  await expect(dialog).toHaveAttribute("data-theme", "assay");
  await column(page, "night").getByText("Hover popover").hover();
  await expect(page.getByRole("tooltip").filter({ hasText: "Source:" })).toBeVisible();
  await expect(dialog).toBeHidden();
  await expect(page.locator("[data-popover]")).toHaveCount(1);
  await page.keyboard.press("Escape");
  await expect(page.locator("[data-popover]")).toHaveCount(0);
});

test("a ticker previews its company on focus and links to its page", async ({ page }) => {
  await page.goto("/dev/kitchen-sink?mock=ok");
  const link = column(page, "night").getByRole("link", { name: "SYN0001" });
  await link.focus();
  const tip = page.getByRole("tooltip");
  await expect(tip).toContainText("Synthetic Co 0001");
  await expect(tip).toContainText("Market cap");
  await expect(tip).toContainText(/Close of/);
  await expect(link).toHaveAttribute("href", "/screener/SYN0001");
});

test("tabs follow the arrow keys and skip disabled tabs", async ({ page }) => {
  await page.goto("/dev/kitchen-sink?mock=ok");
  const tabs = column(page, "night").getByRole("tablist");
  await tabs.getByRole("tab", { name: "Overview" }).click();
  await page.keyboard.press("ArrowRight");
  await expect(tabs.getByRole("tab", { name: "Valuation" })).toHaveAttribute("aria-selected", "true");
  await expect(tabs.getByRole("tab", { name: "Valuation" })).toBeFocused();
  await page.keyboard.press("ArrowRight");
  await page.keyboard.press("ArrowRight"); // Calls is disabled: wraps to Overview
  await expect(tabs.getByRole("tab", { name: "Overview" })).toHaveAttribute("aria-selected", "true");
});

test.describe("reduced motion", () => {
  test.use({ reducedMotion: "reduce" });
  test("a count changes at once, and skeletons don't shimmer", async ({ page }) => {
    await page.goto("/dev/kitchen-sink?mock=ok");
    const c = column(page, "night");
    await c.getByRole("button", { name: "Change the count" }).click();
    await expect(c.getByText("Reduced motion is on")).toBeVisible();
    await expect(c.locator(".num [aria-hidden]").filter({ hasText: /^1,104$/ })).toBeVisible({ timeout: 100 });
    const anim = await c.locator(".skeleton").first().evaluate((el) => getComputedStyle(el).animationName);
    expect(anim).toBe("none");
  });
});

test("a click popover is named, takes focus, and gives it back on Esc", async ({ page }) => {
  await page.goto("/dev/kitchen-sink?mock=ok");
  const trigger = column(page, "night").getByRole("button", { name: "Click popover" });
  await trigger.focus();
  await page.keyboard.press("Enter");
  const dialog = page.getByRole("dialog", { name: "Sample popover" });
  await expect(dialog).toBeVisible();
  // Focus moves into the popover, and Tab reaches the control inside it.
  await expect.poll(() => dialog.evaluate((el) => el.contains(document.activeElement))).toBe(true);
  const link = dialog.getByRole("link", { name: /A control inside/ });
  if (!(await link.evaluate((el) => el === document.activeElement))) await page.keyboard.press("Tab");
  await expect(link).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(dialog).toBeHidden();
  await expect(trigger).toBeFocused();
});

test("the preview gives a missing value its reason, inline", async ({ page }) => {
  await page.goto("/dev/kitchen-sink?mock=ok");
  // SYN0003 has no meaningful market cap in the mock build.
  await column(page, "night").getByRole("link", { name: "SYN0003" }).focus();
  const tip = page.getByRole("tooltip");
  await expect(tip).toContainText("Synthetic Co 0003");
  await expect(tip.getByText(/^n\/m \(.+\)$|^— \(.+\)$/)).toBeVisible();
  // Read-only: nothing in it can take focus.
  expect(await tip.locator("a, button, [tabindex]").count()).toBe(0);
});

test("the preview says when company data didn't load, without controls", async ({ page }) => {
  await page.goto("/dev/kitchen-sink?mock=down");
  await column(page, "night").getByRole("link", { name: "SYN0001" }).focus();
  const tip = page.getByRole("tooltip");
  await expect(tip).toContainText("Company data didn't load. Open the company page to try again.");
  await expect(tip.getByRole("button")).toHaveCount(0);
  await expect(tip.getByRole("alert")).toHaveCount(0);
});
