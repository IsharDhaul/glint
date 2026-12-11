import { expect, test } from "@playwright/test";

// The app shell (docs/design/HANDOFF.md §3, WT-41; Dune, WT-57): a top bar on every page with the
// wordmark, the modules, ⌘K search, Settings and "Ask Nebula"; no side rail; the as-of line;
// every page under the sky; a footer with the sky's credit and no disclaimer; old URLs
// redirecting to the new routes.

// The call reader is listed only while NEXT_PUBLIC_GLINT_CALLS=1 (WT-61).
const CALLS = process.env.NEXT_PUBLIC_GLINT_CALLS === "1";
test.describe("wide screens", () => {
  test.use({ viewport: { width: 1440, height: 900 } });

  test("the top bar lists the modules in order and marks the current page", async ({ page }) => {
    await page.goto("/presets?mock=ok");
    const nav = page.getByRole("navigation", { name: "Main" });
    await expect(nav).toBeVisible();
    await expect(nav.getByRole("listitem")).toHaveText(["Screener", "Research", "Pitches", ...(CALLS ? ["Calls"] : []), "Fund", "Library"]);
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

  test("Ask Nebula is the one primary action, and opens Nebula's page with the composer focused (WT-72)", async ({ page }) => {
    await page.goto("/presets?mock=ok");
    const ask = page.getByRole("banner").getByRole("link", { name: "Ask Nebula" });
    await expect(ask).toHaveAttribute("href", "/nebula");
    await expect(page.getByRole("banner").getByRole("link", { name: "Open your fund" })).toHaveCount(0);
    await ask.click();
    await expect(page).toHaveURL(/\/nebula(\?|$)/);
    await expect(page.locator("#nebula-composer")).toBeFocused();
  });

  test("Lab is out of the bar; its page still answers, under the sky", async ({ page }) => {
    await page.goto("/lab?mock=ok");
    await expect(page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Lab" })).toHaveCount(0);
    await expect(page.getByRole("heading", { level: 1, name: "Lab" })).toBeVisible();
    await expect(page.getByRole("main").locator('[data-backdrop][data-shade="header"]')).toHaveCount(1);
    await expect(page.getByRole("region", { name: "Not built yet" })).toHaveCount(0);
  });

  test("the Library has four tiles, each a plain card that opens its page", async ({ page }) => {
    await page.goto("/library?mock=ok");
    await expect(page.getByRole("heading", { level: 1, name: "Library" })).toBeVisible();
    const tiles = page.getByRole("main").getByRole("listitem");
    await expect(tiles.getByRole("heading")).toHaveText(["Saved screens", "Presets", "Metrics", "How Glint works"]);
    await expect(page.getByRole("main").locator("[data-backdrop]")).toHaveCount(1); // the header band only: no photo doors
    await tiles.getByRole("link", { name: /Every figure Glint computes/ }).click();
    await expect(page).toHaveURL(/\/metrics/);
  });

  test("the bar has ⌘K search and the as-of line; the footer credits the sky and gives no disclaimer", async ({ page }) => {
    await page.goto("/presets?mock=ok");
    const band = page.getByRole("banner");
    await expect(band.getByRole("button", { name: /Search/ })).toHaveAttribute("aria-keyshortcuts", /Meta\+K/);
    await expect(band.getByText(/^Filings as of/)).toBeVisible();
    await expect(band.locator("time").first()).toHaveAttribute("datetime", /\d{4}-\d{2}-\d{2}/);
    const footer = page.getByRole("contentinfo");
    await expect(footer).toContainText("Sky: NASA, ESA, CSA, STScI, JPL-Caltech");
    await expect(footer.getByRole("link")).toHaveText(["Metrics", "Library", "Settings"]);
    await expect(footer).not.toContainText(/investment advice|Paper money only|Unsplash/i);
    // DUNE.md D6: no page says it, anywhere in the shell.
    await expect(page.locator("body")).not.toContainText(/not investment advice|educational tool/i);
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
  for (const name of ["Screener", "Research", "Pitches", ...(CALLS ? ["Calls"] : []), "Fund", "Library", "Settings", "Ask Nebula"])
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

test("the bar is see-through over the sky and takes the ground colour once the page scrolls", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/?mock=ok");
  const bar = page.locator("[data-topbar]");
  await expect(bar).toHaveAttribute("data-solid", "false");
  // The hero's sky starts at the very top of the page, under the bar.
  const hero = await page.locator('main [data-backdrop="home-hero"]').boundingBox();
  const top = await bar.boundingBox();
  expect(hero!.y).toBeLessThanOrEqual(top!.y);
  await page.mouse.wheel(0, 600);
  await expect(bar).toHaveAttribute("data-solid", "true");
  await expect(bar).toBeInViewport();
});
