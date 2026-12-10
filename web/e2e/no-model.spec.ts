import { expect, test } from "@playwright/test";

// Opening a page never starts a model and never writes (CLAUDE.md principle 10; HANDOFF.md §7
// "no model call on page load"). Every route is opened and left alone; the only requests that
// aren't GETs may be the screener's own read of a screen (POST /api/screen, which computes and
// stores nothing).

// The call reader is listed only while NEXT_PUBLIC_GLINT_CALLS=1 (WT-61).
const CALLS = process.env.NEXT_PUBLIC_GLINT_CALLS === "1";
const PAGES = ["/", "/screener", "/screener/SYN0001", "/research/SYN0001", "/research/SYN0100", "/research/SYN0001/filing", "/research/AAPL/filing", "/pitches", "/pitches/mock-pitch-long", ...(CALLS ? ["/calls", "/calls/fict-03-2026q3"] : []), "/fund", "/fund/room", "/fund/room/00000000000000000000000000000062", "/library", "/saved", "/presets", "/metrics", "/about", "/settings", "/lab"];
const READS = new Set(["POST /api/screen"]);

for (const path of PAGES) {
  test(`${path} loads without calling a model or writing anything`, async ({ page }) => {
    const writes: string[] = [];
    page.on("request", (r) => {
      const url = new URL(r.url());
      if (!url.pathname.startsWith("/api/") || r.method() === "GET") return;
      const call = `${r.method()} ${url.pathname}`;
      if (!READS.has(call)) writes.push(call);
    });
    await page.goto(`${path}?mock=ok`);
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    await page.waitForLoadState("networkidle");
    await page.waitForTimeout(600);
    expect(writes).toEqual([]);
  });
}
