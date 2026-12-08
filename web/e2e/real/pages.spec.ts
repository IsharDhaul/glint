import AxeBuilder from "@axe-core/playwright";
import { expect, type Page, test } from "@playwright/test";

// WT-52 step 1, kept: every route on a real build at 1440 and 390, with no failed API call, no
// console or page error, no serious or critical axe violation and no sideways scroll. Then the
// display fixes on the pages WT-52 touched (docs/decisions/WT-52.md findings 1–7). Local only, as
// every spec here: `npx playwright test -c e2e/real pages`, after `glint refresh`. It only reads:
// no report, pitch or fund is made. Companies chosen for what the real build shows on them;
// another build may need others (GLINT_E2E_TICKERS, comma-separated, replaces the screener list).

const TICKERS = (process.env.GLINT_E2E_TICKERS ?? "AAPL,JPM,AVR,JLHL,PARA,AAC").split(",");
// The call reader is listed only while NEXT_PUBLIC_GLINT_CALLS=1 (WT-61).
const CALLS = process.env.NEXT_PUBLIC_GLINT_CALLS === "1";
const ROUTES = [
  "/", "/screener", ...TICKERS.map((t) => `/screener/${t}`), "/research/AAPL", "/research/TSM",
  "/research/AAPL/filing", "/research/O/filing", "/pitches", ...(CALLS ? ["/calls", "/calls/fict-01-2026q3"] : []),
  "/fund", "/fund/room", "/library", "/saved", "/presets", "/metrics", "/settings", "/lab", "/about",
];

async function load(page: Page, route: string) {
  const problems: string[] = [];
  page.on("response", (r) => {
    if (r.url().includes("/api/") && r.status() >= 400) problems.push(`${r.request().method()} ${new URL(r.url()).pathname} → ${r.status()}`);
  });
  page.on("requestfailed", (r) => {
    if (!r.url().includes("_next") && r.failure()?.errorText !== "net::ERR_ABORTED") problems.push(`${r.method()} ${r.url()} ✗ ${r.failure()?.errorText}`);
  });
  page.on("console", (m) => void (m.type() === "error" && problems.push(`console: ${m.text().slice(0, 200)}`)));
  page.on("pageerror", (e) => problems.push(`page: ${String(e).slice(0, 200)}`));
  await page.goto(route, { waitUntil: "networkidle" });
  await page.waitForTimeout(1_000); // charts and previews settle
  return problems;
}

for (const width of [1440, 390]) {
  test.describe(`at ${width}px`, () => {
    test.use({ viewport: { width, height: width > 800 ? 900 : 844 } });
    for (const route of ROUTES) {
      test(`${route} loads clean`, async ({ page }) => {
        const problems = await load(page, route);
        const axe = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
        const serious = axe.violations.filter((v) => v.impact === "serious" || v.impact === "critical").map((v) => `${v.id}: ${v.nodes[0]?.target.join(" ")}`);
        const overflow = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
        expect({ problems, serious, overflow }).toEqual({ problems: [], serious: [], overflow: 0 });
      });
    }
  });
}

test("research: no claim shows a raw key or the bare word 'mixed' (findings 1, 2)", async ({ page }) => {
  await load(page, "/research/AAPL");
  const text = await page.getByRole("main").innerText();
  expect(text).not.toMatch(/\b(line|filing|catalyst|flag)\.[a-z_]+\.[a-z0-9_.]+/);
  expect(text).not.toMatch(/\bmixed\b/);
});

test("company flags name their evidence in words (finding 6)", async ({ page }) => {
  await load(page, "/screener/PARA");
  const flags = page.getByRole("region", { name: "Flags", exact: true });
  await expect(flags).toContainText("Market cap as a share of a day's dollar volume");
  await expect(flags).not.toContainText("market cap to adv");
});

test("the fund has its canopy photo and dates are New York dates (findings 4, 5)", async ({ page }) => {
  await load(page, "/fund");
  await expect(page.locator('[data-backdrop="fund-canopy"]')).toBeVisible();
  await load(page, "/settings");
  await expect(page.getByRole("main")).not.toContainText(/\d{4}-\d{2}-\d{2}T\d{2}:/);
});
