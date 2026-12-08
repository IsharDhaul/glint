import { expect, test, type Page } from "@playwright/test";

// The call reader is hidden (WT-61, docs/design/DUNE.md D8): with NEXT_PUBLIC_GLINT_CALLS off,
// which is the default, no page links to /calls, no navigation says "Calls", the palette offers
// no way there, and /calls and /calls/[id] are the standard not-found page. With the flag on,
// calls.spec.ts runs instead.

test.skip(process.env.NEXT_PUBLIC_GLINT_CALLS === "1", "the call reader is on: calls.spec.ts covers it");

// Every route in the app (src/app/**/page.tsx), with the mock ids the other specs use.
const PAGES = [
  "/",
  "/screener",
  "/screener/SYN0001",
  "/research/SYN0001",
  "/research/SYN0100",
  "/research/SYN0001/filing",
  "/research/AAPL/filing",
  "/pitches",
  "/pitches/mock-pitch-long",
  "/pitches/mock-pitch-short",
  "/fund",
  "/fund/room",
  "/fund/room/00000000000000000000000000000062",
  "/library",
  "/saved",
  "/presets",
  "/metrics",
  "/about",
  "/settings",
  "/lab",
  "/dev/kitchen-sink",
  "/dev/hooks",
];

async function expectNoCalls(page: Page, where: string) {
  await expect(page.locator('a[href^="/calls"]'), `${where}: a link to /calls`).toHaveCount(0);
  for (const nav of await page.getByRole("navigation").all()) await expect(nav, `${where}: "Calls" in navigation`).not.toContainText(/\bCalls\b/);
}

for (const path of PAGES) {
  test(`${path} has no link to calls and no Calls in navigation`, async ({ page }) => {
    await page.goto(`${path}?mock=ok`);
    await expect(page.getByRole("heading", { level: 1 }).first()).toBeVisible();
    await page.waitForLoadState("networkidle");
    await expectNoCalls(page, path);
  });
}

test("the narrow-screen Menu has no Calls item", async ({ page }) => {
  await page.setViewportSize({ width: 1024, height: 800 });
  await page.goto("/presets?mock=ok");
  await page.getByRole("button", { name: "Menu" }).click();
  await expect(page.getByRole("menuitem", { name: /^Fund/ })).toBeVisible();
  await expect(page.getByRole("menuitem", { name: /^Calls/ })).toHaveCount(0);
});

test("no shortcut leads to calls: c is Compare, and does nothing with nothing pinned", async ({ page }) => {
  await page.goto("/screener?mock=ok");
  await expect(page.locator("tbody tr[data-index]").first()).toBeVisible();
  await page.keyboard.press("c");
  await page.waitForTimeout(300);
  expect(new URL(page.url()).pathname).toBe("/screener");
  await page.keyboard.press("g");
  await page.keyboard.press("c");
  await page.waitForTimeout(300);
  expect(new URL(page.url()).pathname).not.toMatch(/^\/calls/);
});

test("the command palette offers no way to calls", async ({ page }) => {
  // As palette.spec.ts: the table's rows mean the page has hydrated and the shortcut is bound.
  await page.goto("/screener?mock=ok");
  await expect(page.locator("tbody tr[data-index]").first()).toBeVisible();
  await page.keyboard.press("/");
  const dialog = page.getByRole("dialog", { name: "Search and commands" });
  await expect(dialog).toBeVisible();
  await dialog.getByRole("combobox").fill("calls");
  await expect(dialog.getByRole("option", { name: /\bcalls?\b/i })).toHaveCount(0);
});

for (const path of ["/calls", "/calls/fict-03-2026q3"]) {
  test(`${path} is the standard not-found page`, async ({ page }) => {
    const res = await page.goto(`${path}?mock=ok`);
    expect(res?.status()).toBe(404);
    await expect(page.getByText("This page could not be found.")).toBeVisible();
    await expect(page.locator('[data-provenance="fictional"]')).toHaveCount(0);
  });
}
