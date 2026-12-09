import { expect, test, type Page } from "@playwright/test";

// WT-62 step 8: one pass over every route in mock mode that the other specs do not make. Each
// route at 1440 and 390 wide loads with no console error, no failed request, one h1 and no
// sideways scroll; and the pages this worktree changed work by keyboard alone.
// Elsewhere: axe at both widths is e2e/a11y.spec.ts; no model call on load is e2e/no-model.spec.ts;
// reduced motion is e2e/rollout-motion.spec.ts and e2e/sky.spec.ts; timings are e2e/rollout-perf.spec.ts.

// The call reader is listed only while NEXT_PUBLIC_GLINT_CALLS=1 (WT-61).
const CALLS = process.env.NEXT_PUBLIC_GLINT_CALLS === "1";
const DEBATE = "/fund/room/00000000000000000000000000000062";
const ROUTES = [
  "/",
  "/screener",
  "/screener/SYN0001",
  "/research/SYN0001",
  "/research/SYN0001/filing",
  "/research/AAPL/filing",
  "/pitches",
  "/pitches/mock-pitch-long",
  "/library",
  "/saved",
  "/presets",
  "/metrics",
  "/about",
  "/settings",
  "/fund",
  "/fund/room",
  DEBATE,
  "/lab",
  ...(CALLS ? ["/calls"] : []),
];

/** Console errors, uncaught errors and failed or refused requests while the page loads and settles. */
function watch(page: Page): string[] {
  const problems: string[] = [];
  page.on("console", (m) => {
    if (m.type() === "error") problems.push(`console: ${m.text().slice(0, 200)}`);
  });
  page.on("pageerror", (e) => problems.push(`uncaught: ${String(e).slice(0, 200)}`));
  page.on("requestfailed", (r) => {
    // A navigation that replaces the page aborts its own pending requests; that is not a failure.
    if (r.failure()?.errorText !== "net::ERR_ABORTED") problems.push(`request failed: ${r.method()} ${new URL(r.url()).pathname} (${r.failure()?.errorText ?? "?"})`);
  });
  page.on("response", (r) => {
    if (r.status() >= 400) problems.push(`HTTP ${String(r.status())}: ${r.request().method()} ${new URL(r.url()).pathname}`);
  });
  return problems;
}

for (const [label, viewport] of [
  ["1440 wide", { width: 1440, height: 900 }],
  ["390 wide", { width: 390, height: 844 }],
] as const) {
  test.describe(label, () => {
    test.use({ viewport });

    for (const path of ROUTES) {
      test(`${path}: no console error, no failed request, one h1, no sideways scroll`, async ({ page }) => {
        const problems = watch(page);
        await page.goto(`${path}?mock=ok`);
        await expect(page.getByRole("heading", { level: 1 })).toHaveCount(1);
        await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
        await page.waitForLoadState("networkidle");
        await page.waitForTimeout(800);
        // Scroll the whole page once, so anything that loads or draws on the way down has its chance to fail.
        await page.evaluate(() => window.scrollTo(0, document.documentElement.scrollHeight));
        await page.waitForTimeout(400);
        expect(problems).toEqual([]);
        expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(viewport.width);
      });
    }
  });
}

test.describe("keyboard only", () => {
  test.use({ viewport: { width: 1440, height: 900 } });

  /** Press Tab until focus is inside <main>, and say what has it. The top bar comes first. */
  async function tabIntoMain(page: Page): Promise<string> {
    for (let i = 0; i < 40; i++) {
      await page.keyboard.press("Tab");
      const inside = await page.evaluate(() => (document.activeElement?.closest("main") ? (document.activeElement.textContent ?? "").trim().replace(/\s+/g, " ").slice(0, 80) : null));
      if (inside !== null) return inside;
    }
    throw new Error("Tab never reached <main>");
  }
  const focused = (page: Page) => page.evaluate(() => (document.activeElement?.textContent ?? "").trim().replace(/\s+/g, " ").slice(0, 80));

  test("Library: Tab reaches the first tile and Enter opens it", async ({ page }) => {
    await page.goto("/library?mock=ok");
    await expect(page.getByRole("list", { name: "Library" }).getByRole("listitem")).toHaveCount(4);
    expect(await tabIntoMain(page)).toContain("Saved screens");
    await page.keyboard.press("Enter");
    await expect(page).toHaveURL(/\/saved/);
    await expect(page.getByRole("heading", { level: 1 })).toHaveText("Saved screens");
  });

  test("Presets: the crumb, then the first preset, which Enter opens in the screener", async ({ page }) => {
    await page.goto("/presets?mock=ok");
    await expect(page.getByRole("article").first()).toBeVisible();
    expect(await tabIntoMain(page)).toBe("Library");
    await page.keyboard.press("Tab");
    const first = await focused(page);
    expect(first.length).toBeGreaterThan(0);
    await page.keyboard.press("Enter");
    await expect(page).toHaveURL(/\/screener\?s=/);
  });

  test("Annual report: the header's way back and its three actions are reached in order", async ({ page }) => {
    await page.goto("/research/AAPL/filing?mock=ok");
    await expect(page.getByRole("region", { name: "Business" })).toBeVisible();
    expect(await tabIntoMain(page)).toBe("Screener");
    const order: string[] = [];
    for (let i = 0; i < 3; i++) {
      await page.keyboard.press("Tab");
      order.push(await focused(page));
    }
    expect(order[0]).toBe("Open research report");
    expect(order[1]).toContain("Add to watchlist");
    expect(order[2]).toContain("Open on EDGAR");
    // Every focused control shows the focus ring (a visible outline or shadow).
    const ring = await page.evaluate(() => {
      const s = getComputedStyle(document.activeElement!);
      return s.outlineStyle !== "none" || s.boxShadow !== "none";
    });
    expect(ring).toBe(true);
  });

  test("Metrics: search by typing, then a category by keyboard", async ({ page }) => {
    await page.goto("/metrics?mock=ok");
    await expect(page.getByRole("article").first()).toBeVisible();
    const total = await page.getByRole("article").count();
    await page.getByRole("searchbox", { name: "Search metrics" }).focus();
    await page.keyboard.type("margin");
    await expect.poll(() => page.getByRole("article").count()).toBeLessThan(total);
    await page.keyboard.press("Tab"); // the first category tab
    await page.keyboard.press("Tab"); // the second
    await page.keyboard.press("Enter");
    await expect(page.getByRole("tab", { selected: true })).not.toHaveText(/^All/);
  });
});
