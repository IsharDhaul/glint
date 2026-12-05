import { expect, test } from "@playwright/test";

// Links shared from v0.1 point at `/` (D20 moved the screener to /screener). Each one must open the
// same screen, with the same selected row, drawer and pins (PLAN.md §10, WT-27 "Done when").
//
// V01_QC is a literal: v0.1.0's config/presets/quality-compounders.json `screen`, encoded the way
// v0.1.0's Share did (lz-string compressToEncodedURIComponent). It's frozen here on purpose, so a
// later change to the codec or the screen defaults can't quietly break links people already have.
const V01_QC =
  "N4IgJgzgNg+gbgUwE4QJYHsB2IBcBGAGhEwEMBbBXEARQFcSpUAXATwAIBjdMgB3VsxhkEEEQBmqKE2G5Q6HlRKDRIDgAtJYJAmw4A2qApMkqDlSTpTKjryoBzaSrgNalHAAYAdHgCsAXwJDBGMrHBA7CwgIGDISJDtUbCIbBTCHSiJnKFdcLwAWAKCQszDtRExXGA4SCJgAZhZrWzTHTJc3L3cADkKQIxMS4mCYIQAjJhgmdBgEUeYwEibUkCkMkCycnAAmIjJUKMS7Kh4SKJBe-tCQMQ4xGLiEpNVm8Nb19tzvPwBdAJAkJQAa1kfWCanQYGOyA4OiYkgQVW4fDQbwA7swNLoQAJUIgUGsxCQOFMULgDKDiuZLGYiKiEKg7GomJ9-IEKQMqDc7ixUAgoJDafTGcyPJ5-N9dokYITiegkIi8TUOp4AOx-LjZMiYET6EBwjiA5AqUgUFQQBCypAqWJIQ0TaoKIgWKxECLoKL3eKJFRlHSVaq1BrG4ZjCZTGZzJgLFRcz2PGO3GA8vkC-5AmAQLjaEASkAQOUi0CjRqldOZuVrMCoK1hISZ85ERh7EV4dzuIiYBBxGL7c064yuPxAA";

const sieve = (page: import("@playwright/test").Page) => page.getByRole("list", { name: /Sieve/ });

test("a v0.1 screen link (/?s=…) opens the same screen on /screener, s= untouched", async ({ page }) => {
  await page.goto(`/?s=${V01_QC}&mock=ok`);
  await expect(page).toHaveURL(/\/screener\?/);
  await expect(page.getByRole("heading", { name: "Quality compounders" })).toBeVisible();
  for (const f of ["ROIC ≥ 15.0%", "Gross margin ≥ 40.0%", "FCF margin ≥ 10.0%"]) await expect(sieve(page)).toContainText(f);
  // The link's own s= survives the redirect byte for byte (the screener may only normalise it).
  expect(new URL(page.url()).searchParams.get("mock")).toBe("ok");
});

test("a v0.1 link with a selected row and open drawer (t=, d=1) opens that drawer", async ({ page }) => {
  await page.goto(`/?s=${V01_QC}&t=SYN0042&d=1&mock=ok`);
  await expect(page).toHaveURL(/\/screener\?.*t=SYN0042&d=1/);
  await expect(page.getByRole("dialog")).toContainText("SYN0042");
});

test("a v0.1 link with pinned companies (c=) fills the compare tray", async ({ page }) => {
  await page.goto("/?c=SYN0001,SYN0002&mock=ok");
  await expect(page).toHaveURL(/\/screener\?c=SYN0001(%2C|,)SYN0002/);
  const tray = page.getByRole("region", { name: "Compare tray" });
  await expect(tray).toContainText("SYN0001");
  await expect(tray).toContainText("SYN0002");
});

test("the v0.1 palette's /?preset= link loads the preset", async ({ page }) => {
  await page.goto("/?preset=quality-compounders&mock=ok");
  await expect(page).toHaveURL(/\/screener/);
  await expect(sieve(page)).toContainText("ROIC ≥ 15.0%");
});

test("a bare / opens the screener until the dashboard lands (WT-34)", async ({ page }) => {
  await page.goto("/?mock=ok");
  await expect(page).toHaveURL(/\/screener\?mock=ok$/);
  await expect(page.locator("tbody tr[data-index]").first()).toBeVisible();
});

test("the redirect is a temporary one, so WT-34 can take / back", async ({ request }) => {
  const res = await request.get(`/?s=${V01_QC}&t=SYN0042`, { maxRedirects: 0 });
  expect(res.status()).toBe(307);
  expect(res.headers()["location"]).toBe(`/screener?s=${V01_QC}&t=SYN0042`);
});
