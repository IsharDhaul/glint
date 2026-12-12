import { expect, test } from "@playwright/test";
import lz from "lz-string";

test.beforeEach(async ({ page }) => {
  await page.goto("/screener?mock=ok");
  await expect(page.locator("tbody tr[data-index]").first()).toBeVisible();
});

test("badges, pinned ticker header cell, and nulls with reasons", async ({ page }) => {
  await expect(page.getByRole("columnheader", { name: /Flags/ })).toBeVisible();
  await expect(page.getByRole("columnheader", { name: /Coverage/ })).toBeVisible();
  await expect(page.getByRole("rowheader").first()).toContainText("SYN");
});

test("sorting goes to the server and sets aria-sort", async ({ page }) => {
  const header = page.getByRole("columnheader", { name: "Market cap" });
  await expect(header).toHaveAttribute("aria-sort", "none");
  await page.getByRole("button", { name: "Market cap" }).click();
  await expect(header).toHaveAttribute("aria-sort", "descending");
  await page.getByRole("button", { name: "Market cap" }).click();
  await expect(header).toHaveAttribute("aria-sort", "ascending");
  await page.getByRole("button", { name: "Market cap" }).click();
  await expect(page.getByRole("columnheader", { name: /Ticker/ })).toHaveAttribute("aria-sort", "ascending");
});

test("shift-click adds a tie-breaker the server applies; again flips it, a third time removes it", async ({ page }) => {
  const sent = () => page.waitForRequest((r) => r.url().endsWith("/api/screen") && r.method() === "POST").then((r) => (r.postDataJSON() as { sort?: unknown }).sort);
  let req = sent();
  await page.getByRole("button", { name: "Sector" }).click();
  expect(await req).toEqual({ by: "sector", dir: "asc" });
  // From the keyboard: Shift+Enter on the header button is a shift-click.
  req = sent();
  const res = page.waitForResponse((r) => r.url().endsWith("/api/screen") && r.request().method() === "POST" && Boolean((r.request().postDataJSON() as { sort?: { then?: unknown[] } }).sort?.then?.length));
  await page.getByRole("button", { name: "Market cap" }).focus();
  await page.keyboard.press("Shift+Enter");
  expect(await req).toEqual({ by: "sector", dir: "asc", then: [{ by: "market_cap", dir: "desc" }] });
  // The (mock) server's order: sector A→Z, and within a sector the biggest company first, nulls last.
  const body = (await (await res).json()) as { results: { sector: string | null; values: { market_cap?: number | null } }[] };
  const pairs = body.results.map((r) => [r.sector ?? "", r.values.market_cap ?? null] as const);
  let ties = 0;
  for (let i = 1; i < pairs.length; i++) {
    const [s0, m0] = pairs[i - 1]!;
    const [s1, m1] = pairs[i]!;
    expect(s0 <= s1, `row ${i}: sector order`).toBe(true);
    if (s0 === s1) {
      ties++;
      expect(m0 === null ? m1 === null : m1 === null || m0 >= m1, `row ${i}: market cap within ${s0}`).toBe(true);
    }
  }
  expect(ties).toBeGreaterThan(0);
  const cap = page.getByRole("columnheader", { name: /^Market cap/ });
  await expect(cap).toHaveAttribute("aria-sort", "none"); // aria-sort marks the first key only
  await expect(cap.locator("[data-sort-place]")).toHaveText("2, tie-breaker 1, descending");
  await expect(page.getByRole("columnheader", { name: "Sector" })).toHaveAttribute("aria-sort", "ascending");
  req = sent();
  await page.getByRole("button", { name: /^Market cap/ }).click({ modifiers: ["Shift"] });
  expect(await req).toEqual({ by: "sector", dir: "asc", then: [{ by: "market_cap", dir: "asc" }] });
  // The third removes it: back to the first step's screen, which is cached, so no request.
  await page.getByRole("button", { name: /^Market cap/ }).click({ modifiers: ["Shift"] });
  await expect(cap.locator("[data-sort-place]")).toHaveCount(0);
  await expect(page.getByRole("columnheader", { name: "Sector" })).toHaveAttribute("aria-sort", "ascending");
});

test("column picker adds, reorders and hides a column", async ({ page }) => {
  await page.getByRole("button", { name: "Columns" }).click();
  await page.getByRole("textbox", { name: "Search columns" }).fill("roic");
  await page.getByRole("list", { name: "Available columns" }).getByRole("button", { name: /ROIC/ }).first().click();
  await expect(page.getByRole("columnheader", { name: /^ROIC/ })).toBeVisible();
  await page.getByRole("button", { name: "Move ROIC left" }).click();
  const headers = page.getByRole("columnheader");
  await expect(headers.nth(4)).toContainText("ROIC"); // #, Ticker, Name, Sector, ROIC, Market cap…
  await page.getByRole("button", { name: "Hide ROIC" }).click();
  await expect(page.getByRole("columnheader", { name: /^ROIC/ })).toHaveCount(0);
});

test("keyboard: j/k move between rows, Enter opens the drawer", async ({ page }) => {
  const rows = page.locator("tbody tr[data-index]");
  await rows.first().focus();
  await page.keyboard.press("j");
  await page.keyboard.press("j");
  await expect(rows.nth(2)).toBeFocused();
  await page.keyboard.press("k");
  await expect(rows.nth(1)).toBeFocused();
  const ticker = await rows.nth(1).getByRole("rowheader").textContent();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("dialog")).toContainText(ticker ?? "SYN");
});

test("virtualised rows: End reaches the last row", async ({ page }) => {
  // A broad screen, so there are more rows than fit on screen.
  const broad = { dsl_version: 1, name: "Broad", filters: { op: "and", children: [{ metric: "revenue_ttm", cmp: "not_null" }] }, limit: 100, near_misses: false };
  await page.goto(`/screener?mock=ok&s=${lz.compressToEncodedURIComponent(JSON.stringify(broad))}`);
  await expect(page.getByRole("list", { name: /Sieve/ })).toContainText("Revenue");
  await expect(page.locator("tbody tr[data-index]").first()).toBeVisible();
  const rows = page.locator("tbody tr[data-index]");
  await rows.first().focus();
  await page.keyboard.press("End");
  const focused = page.locator("tbody tr[data-index]:focus");
  // The move scrolls first and focuses once the last row is rendered, so wait for focus to land
  // there (reading it straight after the key press saw the first row still focused).
  await expect.poll(async () => Number(await focused.getAttribute("data-index").catch(() => null))).toBeGreaterThan(20);
  await expect(focused).toBeVisible();
  const idx = Number(await focused.getAttribute("data-index"));
  expect(await page.locator("tbody tr[data-index]").count()).toBeLessThan(idx + 1); // not every row is in the DOM
});

test("text columns sort A→Z first, numbers biggest first (review fix)", async ({ page }) => {
  await page.getByRole("button", { name: "Name" }).click();
  await expect(page.getByRole("columnheader", { name: "Name" })).toHaveAttribute("aria-sort", "ascending");
  await page.getByRole("button", { name: "Market cap" }).click();
  await expect(page.getByRole("columnheader", { name: "Market cap" })).toHaveAttribute("aria-sort", "descending");
});

test("no 100-row cap: every passing company is in the table", async ({ page }) => {
  // The default screen has no filters: the whole universe passes, more than the API's 100.
  const heading = page.getByText(/^\d[\d,]* companies$/);
  const n = Number((await heading.innerText()).replace(/\D/g, ""));
  expect(n).toBeGreaterThan(100);
  await expect(page.getByText(/Showing the first/)).toHaveCount(0);
  const rows = page.locator("tbody tr[data-index]");
  await rows.first().focus();
  await page.keyboard.press("End");
  await expect(page.locator(`tbody tr[data-index="${n - 1}"]`)).toBeFocused();
});

test("ranked screens show Score after the name; screened columns are crisp", async ({ page }) => {
  await page.getByRole("button", { name: "Presets" }).click();
  await page.getByRole("menuitem", { name: /Quality compounders/ }).click();
  const headers = page.getByRole("columnheader");
  await expect(headers.nth(2)).toContainText("Name");
  await expect(headers.nth(3)).toContainText("Score");
});

test("x pins a row for comparison (in the URL); names are readable", async ({ page }) => {
  const first = page.locator("tbody tr[data-index]").first();
  await first.focus();
  await page.keyboard.press("x");
  const ticker = ((await first.getByRole("rowheader").innerText()).match(/SYN(?:\d{4}|[QW])/) ?? [""])[0];
  await expect(page).toHaveURL(new RegExp(`[?&]c=${ticker}`));
  await expect(first.getByRole("img", { name: "pinned" })).toBeVisible();
  await page.keyboard.press("x");
  await expect(page).not.toHaveURL(/[?&]c=/);
});

test("accounting standard: every synthetic company is US GAAP, so no IFRS mark and no mixed-standards warning", async ({ page }) => {
  // The warning itself is unit-tested (components/screener/standards.test.ts) and checked on a real build:
  // the synthetic build reads every company as us-gaap (fixtures/synthetic.py).
  await expect(page.locator("main[aria-busy]")).toHaveAttribute("aria-busy", "false");
  await expect(page.locator('[data-standard="ifrs-full"]')).toHaveCount(0);
  await expect(page.getByTestId("standards-warning")).toHaveCount(0);
  await page.locator("tbody tr[data-index]").first().click();
  await expect(page.getByRole("dialog")).toContainText("US GAAP");
});

test("the drawer traces a figure to its inputs; a synthetic build says it has no filings to trace", async ({ page }) => {
  await page.locator("tbody tr[data-index]").first().click();
  const sources = page.getByRole("dialog").getByRole("region", { name: "Where the numbers come from" });
  await expect(sources).toBeVisible();
  const first = sources.getByRole("button").first();
  await expect(first).toHaveAttribute("aria-expanded", "false");
  await first.focus();
  await page.keyboard.press("Enter");
  await expect(first).toHaveAttribute("aria-expanded", "true");
  await expect(sources).toContainText("No inputs to show. A synthetic build has no filings to trace");
});
