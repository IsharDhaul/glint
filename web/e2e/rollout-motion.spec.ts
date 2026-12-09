import { expect, test, type Page } from "@playwright/test";

// WT-62 step 7 (docs/design/MOTION.md §5, §12, §13), on every page that is not Home or the agent
// room: cards rise as they enter, tied to scroll, and every card has finished by the bottom of the
// page; one primary card per page is what the sky points at; reduced motion shows final states;
// nothing tilts or grows under the cursor outside Home.

test.use({ viewport: { width: 1440, height: 900 } });

// A headless browser draws in software, where the sky stands still (WT-58). These tests are about
// the moving sky, so they hold it live, as e2e/sky.spec.ts does.
const HOLD = () => {
  window.__glintSkyHold = true;
};
const ready = (page: Page) => page.waitForFunction(() => (window.__glintSky?.state().drawn ?? 0) > 0);

/** Each page, and the selector of its primary card (null where no one card is primary: a uniform list). */
const PAGES: { path: string; primary: string | null }[] = [
  { path: "/library", primary: 'ul[aria-label="Library"]' },
  { path: "/saved", primary: 'section[aria-labelledby="saved-trail-h"]' },
  { path: "/presets", primary: null },
  { path: "/metrics", primary: null },
  { path: "/settings", primary: 'section[aria-labelledby="settings-mandate"]' },
  { path: "/lab", primary: 'section[aria-labelledby="lab-report"]' },
  { path: "/research/SYN0001", primary: "figure[data-constellation]" },
  { path: "/research/AAPL/filing", primary: 'section:has(> div > h2:text-is("Risks")) .reveal' },
  { path: "/pitches", primary: null },
  { path: "/pitches/mock-pitch-long", primary: '[role="region"][aria-label="Slide"]' },
  { path: "/screener/SYN0001", primary: 'section[aria-label="Price"]' },
  { path: "/fund", primary: 'section:has(> div > div > h2:text-is("Value against SPY"))' },
];

const opacities = (page: Page) =>
  page.evaluate(() => {
    const out: { top: number; bottom: number; opacity: number; translate: string; transform: string }[] = [];
    for (const el of document.querySelectorAll<HTMLElement>(".reveal")) {
      if (el.getClientRects().length === 0) continue;
      const box = el.getBoundingClientRect();
      const style = getComputedStyle(el);
      out.push({ top: box.top, bottom: box.bottom, opacity: Number(style.opacity), translate: style.translate, transform: style.transform });
    }
    return out;
  });

async function open(page: Page, path: string) {
  await page.goto(`${path}?mock=ok`);
  await ready(page);
  await page.waitForLoadState("networkidle");
  await expect(page.locator(".reveal").first()).toBeAttached();
}

test.describe("with the sky moving", () => {
  test.beforeEach(async ({ page }) => {
    await page.addInitScript(HOLD);
  });

  for (const { path, primary } of PAGES) {
    test(`${path}: cards are reveals, the first window never waits, and every card has finished at the foot of the page`, async ({ page }) => {
      await open(page, path);
      expect((await page.evaluate(() => window.__glintSky!.state().mode))).toBe("live");
      // Content in the first window is shown at once.
      for (const r of await opacities(page)) if (r.top < 900 * 0.7) expect(r.opacity).toBe(1);

      // At the bottom of the page every card on screen has finished: full opacity, no offset left.
      await page.evaluate(() => window.scrollTo(0, document.documentElement.scrollHeight));
      await expect
        .poll(async () => (await opacities(page)).filter((r) => r.bottom > 0 && r.top < 900).every((r) => r.opacity === 1 && ["none", "0px"].includes(r.translate)))
        .toBe(true);
      // Only opacity and translate ever change on a reveal: no scale, no tilt.
      for (const r of await opacities(page)) expect(r.transform).toBe("none");

      if (primary) {
        // The primary card is what the sky picks when the cursor is on it.
        const card = page.locator(primary).first();
        await card.scrollIntoViewIfNeeded();
        await page.mouse.move(2, 450); // off every card first
        const box = (await card.boundingBox())!;
        await page.mouse.move(box.x + Math.min(box.width / 2, 200), box.y + Math.min(box.height / 2, 120));
        await expect.poll(() => page.evaluate(() => window.__glintSky!.state().active)).not.toBeNull();
        // Hovering changes nothing about the card itself: no growth and no tilt outside Home.
        const shape = await card.evaluate((el) => {
          const s = getComputedStyle(el);
          return { transform: s.transform, scale: s.scale, rotate: s.rotate, perspective: s.perspective };
        });
        expect(shape).toEqual({ transform: "none", scale: "none", rotate: "none", perspective: "none" });
      }
    });
  }
});

test.describe("reduced motion", () => {
  test.use({ reducedMotion: "reduce" });

  for (const { path } of PAGES) {
    test(`${path}: every card is shown in its final state without scrolling`, async ({ page }) => {
      await page.addInitScript(HOLD);
      await open(page, path);
      for (const r of await opacities(page)) {
        expect(r.opacity).toBe(1);
        expect(["none", "0px"]).toContain(r.translate);
      }
    });
  }
});
