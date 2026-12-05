import { expect, test } from "@playwright/test";

// The app shell (PLAN.md §4.9, WT-23 step 3): band with ⌘K, the left rail with every entry,
// the as-of line, stub pages naming their worktree, and the theme switch.

test.describe("wide screens", () => {
  test.use({ viewport: { width: 1440, height: 900 } });

  test("the rail lists every entry in order and marks the current page", async ({ page }) => {
    await page.goto("/presets?mock=ok");
    const rail = page.getByRole("navigation", { name: "Main" });
    await expect(rail).toBeVisible();
    const main = rail.getByRole("list").first().getByRole("listitem");
    await expect(main).toHaveText([/^Home/, /^Screener/, /^Research/, /^Calls/, /^Pitches/, /^Fund/, /^Agent room/]);
    await expect(rail.getByRole("link", { name: "Presets" })).toHaveAttribute("aria-current", "page");
    await expect(rail.getByRole("link", { name: /^Screener/ })).not.toHaveAttribute("aria-current", /.+/);
    // Home is the page at "/"; a page that isn't built yet says so to a screen reader.
    await expect(rail.getByRole("link", { name: "Home" })).toHaveAttribute("href", "/");
    await expect(rail.getByRole("link", { name: "Home" })).not.toHaveAttribute("aria-current", /.+/);
    await expect(rail.getByRole("link", { name: "Calls (not built yet)" })).toHaveAttribute("href", "/calls");
    // No Menu button: the rail is the navigation here.
    await expect(page.getByRole("button", { name: "Menu" })).toBeHidden();
  });

  test("Research opens the command palette", async ({ page }) => {
    await page.goto("/presets?mock=ok");
    await page.getByRole("navigation", { name: "Main" }).getByRole("button", { name: /Research/ }).click();
    await expect(page.getByRole("dialog", { name: "Search and commands" })).toBeVisible();
  });

  test("the rail marks Research on a company page and Screener on /screener", async ({ page }) => {
    await page.goto("/company/SYN0001?mock=ok");
    const rail = page.getByRole("navigation", { name: "Main" });
    await expect(rail.getByRole("button", { name: /Research/ })).toHaveAttribute("aria-current", "page");
    await page.goto("/screener?mock=ok");
    await expect(rail.getByRole("link", { name: /^Screener/ })).toHaveAttribute("aria-current", "page");
  });

  for (const [label, path, wt] of [
    ["Calls", "/calls", "WT-31"],
    ["Pitches", "/pitches", "WT-32"],
    ["Fund", "/fund", "WT-34"],
    ["Agent room", "/room", "WT-34"],
    ["Saved", "/saved", "WT-27"],
    ["Settings", "/settings", "WT-34"],
  ] as const) {
    test(`${label} opens a stub that names ${wt}`, async ({ page }) => {
      await page.goto("/presets?mock=ok");
      await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: new RegExp(`^${label}`) }).click();
      await expect(page).toHaveURL(new RegExp(`${path}(\\?|$)`));
      const stub = page.getByRole("region", { name: "Not built yet" });
      await expect(stub).toContainText(`${wt} builds it`);
      await expect(stub.getByRole("link", { name: "Run a screen in the meantime" })).toHaveAttribute("href", "/screener");
    });
  }

  test("detail stubs exist for pitches and debates", async ({ page }) => {
    for (const [path, wt] of [
      ["/pitches/p-1", "WT-32"],
      ["/room/d-1", "WT-34"],
    ]) {
      await page.goto(`${path}?mock=ok`);
      await expect(page.getByRole("region", { name: "Not built yet" })).toContainText(`${wt} builds it`);
    }
  });

  test("the band has ⌘K search, the paper-only tag and the as-of line", async ({ page }) => {
    await page.goto("/presets?mock=ok");
    const band = page.getByRole("banner");
    await expect(band.getByRole("button", { name: /Search/ })).toHaveAttribute("aria-keyshortcuts", /Meta\+K/);
    await expect(band.getByText("Paper only · no real money")).toBeVisible();
    await expect(band.getByText(/^Filings as of/)).toBeVisible();
    await expect(band.locator("time").first()).toHaveAttribute("datetime", /\d{4}-\d{2}-\d{2}/);
  });
});

test("Night is the default; Assay sticks across a reload and pages", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/presets?mock=ok");
  const html = page.locator("html");
  await expect(html).toHaveAttribute("data-theme", "night");
  const theme = page.getByRole("radiogroup", { name: "Theme" });
  await expect(theme.getByRole("radio", { name: "Night" })).toHaveAttribute("aria-checked", "true");
  await theme.getByRole("radio", { name: "Assay" }).click();
  await expect(html).toHaveAttribute("data-theme", "assay");
  const ground = await page.evaluate(() => getComputedStyle(document.body).backgroundColor);
  await page.reload();
  await expect(html).toHaveAttribute("data-theme", "assay");
  await page.goto("/metrics?mock=ok");
  await expect(html).toHaveAttribute("data-theme", "assay");
  expect(await page.evaluate(() => getComputedStyle(document.body).backgroundColor)).toBe(ground);
});

test("phones switch the theme from the Settings menu", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/presets?mock=ok");
  await expect(page.getByRole("radiogroup", { name: "Theme" })).toBeHidden();
  await page.getByRole("button", { name: "Settings" }).click();
  await page.getByRole("menuitemradio", { name: "Assay theme" }).click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "assay");
});

test("tablets get the rail's entries from the band's Menu", async ({ page }) => {
  await page.setViewportSize({ width: 1024, height: 800 });
  await page.goto("/presets?mock=ok");
  await expect(page.getByRole("navigation", { name: "Main" })).toBeHidden();
  // The Menu is the navigation landmark while the rail is hidden.
  await expect(page.getByRole("navigation", { name: "Site menu" })).toBeVisible();
  await page.getByRole("button", { name: "Menu" }).click();
  for (const name of ["Screener", "Research", "Calls", "Pitches", "Fund", "Agent room", "Saved", "Presets", "Metrics", "About", "Settings"])
    await expect(page.getByRole("menuitem", { name: new RegExp(`^${name}`) })).toBeVisible();
  await page.getByRole("menuitem", { name: /^Fund/ }).click();
  await expect(page).toHaveURL(/\/fund/);
});
