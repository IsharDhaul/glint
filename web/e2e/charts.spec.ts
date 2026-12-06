import { expect, test, type Page } from "@playwright/test";

// WT-23's chart wrappers on the kitchen sink (sample inputs), in both themes.

test.use({ viewport: { width: 1440, height: 900 } });

const column = (page: Page, theme: "night" | "assay") => page.locator(`[data-chart-column="${theme}"]`);

for (const theme of ["night", "assay"] as const) {
  test(`${theme}: the price chart draws with TradingView's attribution logo on`, async ({ page }) => {
    await page.goto("/dev/kitchen-sink?mock=ok");
    const c = column(page, theme);
    const chart = c.locator("[data-price-chart]");
    await expect(chart).toHaveAttribute("data-ready", "true");
    await expect(chart.locator("canvas").first()).toBeVisible();
    const logo = chart.locator('a[href*="tradingview"]');
    await expect(logo).toBeVisible();
    await expect(logo).toHaveAttribute("aria-label", "Charting by TradingView");
    // The text alternative is computed from the same closes.
    await expect(c.getByRole("figure", { name: /^SYN0001 sample closes$/ })).toContainText(/\$27\.94 at the close of .*2026/);
    await expect(c.getByRole("figure", { name: /^SYN0001 sample closes$/ })).toContainText("Filing pins: Q on");

    await c.getByRole("button", { name: "Compare with the index" }).click();
    await expect(c.getByRole("figure", { name: /against a sample index, as % change/ })).toContainText("Compared with Sample index.");
    await expect(chart).toHaveAttribute("data-ready", "true");
  });
}

test("the chart repaints, not redraws, when the page theme changes", async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem("glint.theme", "night"));
  await page.goto("/dev/kitchen-sink?mock=ok");
  // The page-themed chart (no markers passed: the default must not rebuild it on each render).
  const chart = page.locator("[data-page-chart] [data-price-chart]");
  await expect(chart).toHaveAttribute("data-ready", "true");
  await expect(chart).toHaveAttribute("data-painted-theme", "night");
  // Tag the live canvas: a rebuild would replace it with an untagged one.
  await chart.locator("canvas").first().evaluate((el) => el.setAttribute("data-original", "1"));
  // The light theme has no switch (parked, docs/decisions/WT-41.md): change it the way a stored
  // choice does, on the root element.
  await page.evaluate(() => (document.documentElement.dataset.theme = "assay"));
  await expect(page.locator("html")).toHaveAttribute("data-theme", "assay");
  await expect(chart).toHaveAttribute("data-painted-theme", "assay");
  await expect(chart.locator("canvas[data-original]")).toHaveCount(1);
});

test("marks carry text alternatives from their inputs", async ({ page }) => {
  await page.goto("/dev/kitchen-sink?mock=ok");
  const c = column(page, "night");
  await expect(c.getByRole("list", { name: "Sample sieve" }).getByRole("listitem")).toHaveCount(3);
  await expect(c.getByRole("listitem", { name: /^ROIC ≥ 15\.0%: 1,104 kept, 931 failed, 2,777 had no data\.$/ })).toBeVisible();
  await expect(c.getByRole("img", { name: "Sample ROIC distribution with a threshold at 15%" })).toBeVisible();
  // Bins from 15% up: 40 + 28 + 19 + 12 + 7 + 4 (no bin straddles the threshold here).
  await expect(c.getByText("110 at or above 15.0%")).toBeVisible();
  await expect(c.getByRole("img", { name: "Sample ROIC: p87 in its sector" })).toBeVisible();
  await expect(c.getByRole("img", { name: /^SYN0002 sample closes: down \d+\.\d% over 7 points\.$/ })).toBeVisible();
  const meter = c.getByRole("meter", { name: "Conviction" });
  await expect(meter).toHaveAttribute("aria-valuetext", "leaning approve, on a scale from reject to approve");
  await expect(c.getByText("The agents' opinion, not a forecast.")).toBeVisible();
});

test("panels rearrange from the keyboard, with announcements", async ({ page }) => {
  await page.goto("/dev/kitchen-sink?mock=ok");
  const c = column(page, "assay");
  const grid = c.getByRole("list", { name: "Sample panels (assay)" });
  const firstTitle = () => grid.getByRole("listitem").first().getByRole("heading", { level: 2 }).innerText();
  expect(await firstTitle()).toBe("Sieve");
  const handle = grid.getByRole("button", { name: "Move Sieve" });
  await handle.focus();
  // Each grid has its own live region; only the one being used announces anything.
  const live = page.locator('[id^="DndLiveRegion"]').filter({ hasText: /Sieve/ });
  await page.keyboard.press("Space");
  await expect(handle).toHaveAttribute("aria-pressed", "true");
  // Wait for each announcement before the next key: dnd-kit measures the drop targets first.
  await expect(live).toContainText("Sieve is over position 1 of 3.");
  await page.keyboard.press("ArrowRight");
  await expect(live).toContainText("Sieve is over position 2 of 3.");
  await page.keyboard.press("Space");
  await expect(live).toContainText("Dropped Sieve at position 2 of 3.");
  await expect(handle).not.toHaveAttribute("aria-pressed", "true");
  // The instructions screen readers hear on focus.
  await expect(page.getByText(/To move a panel, press Space/).first()).toBeAttached();
  await expect.poll(firstTitle).toBe("Histogram");
});

test("panels rearrange by dragging the handle", async ({ page }) => {
  await page.goto("/dev/kitchen-sink?mock=ok");
  const grid = column(page, "night").getByRole("list", { name: "Sample panels (night)" });
  const handle = grid.getByRole("button", { name: "Move Sieve" });
  const target = grid.locator('[data-grid-item="hist"]');
  await grid.evaluate((el) => el.scrollIntoView({ block: "center" }));
  const a = (await handle.boundingBox())!;
  const b = (await target.boundingBox())!;
  await page.mouse.move(a.x + a.width / 2, a.y + a.height / 2);
  await page.mouse.down();
  await page.mouse.move(a.x + 20, a.y + 10, { steps: 4 });
  await page.mouse.move(b.x + b.width / 2, b.y + b.height / 2, { steps: 12 });
  await page.mouse.up();
  await expect.poll(() => grid.getByRole("listitem").first().getByRole("heading", { level: 2 }).innerText()).toBe("Histogram");
});
