import { expect, test } from "@playwright/test";

// The app shell (docs/design/HANDOFF.md §3, WT-41): a top bar on every page with the wordmark,
// the modules, ⌘K search and the way into the fund; no side rail; the as-of line; stub pages on
// their forest photo; old URLs redirecting to the new routes.

test.describe("wide screens", () => {
  test.use({ viewport: { width: 1440, height: 900 } });

  test("the top bar lists the modules in order and marks the current page", async ({ page }) => {
    await page.goto("/presets?mock=ok");
    const nav = page.getByRole("navigation", { name: "Main" });
    await expect(nav).toBeVisible();
    await expect(nav.getByRole("listitem")).toHaveText(["Screener", "Research", "Pitches", "Calls", "Fund", "Library", "Lab"]);
    // Presets is one of the Library's pages.
    await expect(nav.getByRole("link", { name: "Library" })).toHaveAttribute("aria-current", "page");
    await expect(nav.getByRole("link", { name: "Screener" })).not.toHaveAttribute("aria-current", /.+/);
    // No Menu button and no side rail: the bar is the navigation here.
    await expect(page.getByRole("button", { name: "Menu" })).toBeHidden();
    await expect(page.getByRole("navigation")).toHaveCount(1); // Main only (the Site menu is hidden)
  });

  test("the brand is the wordmark, linking home; there is no theme switch", async ({ page }) => {
    await page.goto("/presets?mock=ok");
    const home = page.getByRole("banner").getByRole("link", { name: "Glint, home" });
    await expect(home).toHaveAttribute("href", "/");
    expect(await home.locator("span").first().evaluate((el) => getComputedStyle(el).fontFamily)).toContain("Cormorant Garamond");
    await expect(page.getByRole("radiogroup", { name: "Theme" })).toHaveCount(0);
    await page.getByRole("button", { name: "Settings" }).click();
    await expect(page.getByRole("menuitemradio", { name: /theme/i })).toHaveCount(0);
    await expect(page.getByRole("menuitemradio", { name: "Compact rows" })).toBeVisible();
  });

  test("Research opens the command palette", async ({ page }) => {
    await page.goto("/presets?mock=ok");
    await page.getByRole("navigation", { name: "Main" }).getByRole("button", { name: "Research" }).click();
    await expect(page.getByRole("dialog", { name: "Search and commands" })).toBeVisible();
  });

  test("Screener is marked on the screener and on a company's detail page", async ({ page }) => {
    const nav = page.getByRole("navigation", { name: "Main" });
    await page.goto("/screener/SYN0001?mock=ok");
    await expect(nav.getByRole("link", { name: "Screener" })).toHaveAttribute("aria-current", "page");
    await page.goto("/screener?mock=ok");
    await expect(nav.getByRole("link", { name: "Screener" })).toHaveAttribute("aria-current", "page");
  });

  test("Open your fund goes to the fund", async ({ page }) => {
    await page.goto("/presets?mock=ok");
    await page.getByRole("banner").getByRole("link", { name: "Open your fund" }).click();
    await expect(page).toHaveURL(/\/fund(\?|$)/);
    await expect(page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Fund" })).toHaveAttribute("aria-current", "page");
  });

  for (const [label, path, wt] of [
    ["Pitches", "/pitches", "WT-47"],
    ["Lab", "/lab", "WT-49"],
  ] as const) {
    test(`${label} opens a stub on its forest photo that names ${wt}`, async ({ page }) => {
      await page.goto("/presets?mock=ok");
      await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: label }).click();
      await expect(page).toHaveURL(new RegExp(`${path}(\\?|$)`));
      await expect(page.getByRole("main").locator("[data-forest]")).toHaveCount(1);
      const stub = page.getByRole("region", { name: "Not built yet" });
      await expect(stub).toContainText(`${wt} builds it`);
      await expect(stub.getByRole("link", { name: "Run a screen in the meantime" })).toHaveAttribute("href", "/screener");
    });
  }

  test("detail and settings stubs exist", async ({ page }) => {
    for (const [path, wt] of [
      ["/pitches/p-1", "WT-47"],
      ["/fund/room", "The second half of WT-48"],
      ["/fund/room/d-1", "The second half of WT-48"],
      ["/saved", "WT-51"],
      ["/settings", "WT-51"],
    ]) {
      await page.goto(`${path}?mock=ok`);
      await expect(page.getByRole("region", { name: "Not built yet" })).toContainText(`${wt} builds it`);
    }
  });

  test("the Library has four doors, each on its own photo", async ({ page }) => {
    await page.goto("/library?mock=ok");
    await expect(page.getByRole("heading", { level: 1, name: "Library" })).toBeVisible();
    const doors = page.getByRole("main").getByRole("listitem");
    await expect(doors.getByRole("heading")).toHaveText(["Saved", "Presets", "Metrics", "How Glint works"]);
    await doors.getByRole("link", { name: /^Metrics/ }).click();
    await expect(page).toHaveURL(/\/metrics/);
  });

  test("the bar has ⌘K search and the as-of line; paper money is stated in the footer", async ({ page }) => {
    await page.goto("/presets?mock=ok");
    const band = page.getByRole("banner");
    await expect(band.getByRole("button", { name: /Search/ })).toHaveAttribute("aria-keyshortcuts", /Meta\+K/);
    await expect(band.getByText(/^Filings as of/)).toBeVisible();
    await expect(band.locator("time").first()).toHaveAttribute("datetime", /\d{4}-\d{2}-\d{2}/);
    const footer = page.getByRole("contentinfo");
    await expect(footer).toContainText("Educational tool. Not investment advice. Paper money only.");
    await expect(footer).toContainText("Forest photographs from Unsplash");
    await expect(footer.getByRole("link", { name: "How Glint works" })).toHaveAttribute("href", "/about");
  });
});

test.describe("old URLs redirect (HANDOFF.md §3)", () => {
  test("/company/[ticker] opens the company's detail page, query kept", async ({ page }) => {
    await page.goto("/company/SYN0001?mock=ok");
    await expect(page).toHaveURL(/\/screener\/SYN0001\?mock=ok$/);
    await expect(page.getByRole("heading", { level: 1 })).toContainText("SYN0001");
  });

  test("/room and /room/[id] move under the fund", async ({ page }) => {
    await page.goto("/room?mock=ok");
    await expect(page).toHaveURL(/\/fund\/room\?mock=ok$/);
    await page.goto("/room/d-1?mock=ok");
    await expect(page).toHaveURL(/\/fund\/room\/d-1\?mock=ok$/);
  });
});

test("Night is the default theme; a stored light theme still applies (parked, no switch)", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/presets?mock=ok");
  const html = page.locator("html");
  await expect(html).toHaveAttribute("data-theme", "night");
  await page.evaluate(() => localStorage.setItem("glint.theme", "assay"));
  await page.reload();
  await expect(html).toHaveAttribute("data-theme", "assay");
});

test("tablets get the modules from the bar's Menu", async ({ page }) => {
  await page.setViewportSize({ width: 1024, height: 800 });
  await page.goto("/presets?mock=ok");
  await expect(page.getByRole("navigation", { name: "Main" })).toBeHidden();
  // The Menu is the navigation landmark while the modules are hidden.
  await expect(page.getByRole("navigation", { name: "Site menu" })).toBeVisible();
  await page.getByRole("button", { name: "Menu" }).click();
  for (const name of ["Screener", "Research", "Pitches", "Calls", "Fund", "Library", "Lab", "Settings"])
    await expect(page.getByRole("menuitem", { name: new RegExp(`^${name}`) })).toBeVisible();
  await page.getByRole("menuitem", { name: /^Fund/ }).click();
  await expect(page).toHaveURL(/\/fund/);
});

test("phones: the bar is one row and nothing scrolls sideways", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  for (const path of ["/library", "/fund", "/lab"]) {
    await page.goto(`${path}?mock=ok`);
    await page.waitForLoadState("networkidle");
    expect(await page.evaluate(() => document.documentElement.scrollWidth), path).toBeLessThanOrEqual(390);
  }
  expect((await page.locator("[data-topbar]").boundingBox())!.height).toBe(64);
});

test("the bar is see-through over the page's photo and takes the ground colour once the page scrolls", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/?mock=ok");
  const bar = page.locator("[data-topbar]");
  await expect(bar).toHaveAttribute("data-solid", "false");
  // The hero photo starts at the very top of the page, under the bar.
  const hero = await page.locator('main [data-forest="home-hero"]').boundingBox();
  const top = await bar.boundingBox();
  expect(hero!.y).toBeLessThanOrEqual(top!.y);
  await page.mouse.wheel(0, 600);
  await expect(bar).toHaveAttribute("data-solid", "true");
  await expect(bar).toBeInViewport();
});
