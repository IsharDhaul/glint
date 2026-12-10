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

test.describe("with the sky moving: tooltips and phones", () => {
  test.beforeEach(async ({ page }) => {
    await page.addInitScript(HOLD);
  });

  test("a tooltip that runs past the foot of its card is drawn over the next card, not under it", async ({ page }) => {
    // A reveal is its own stacking layer, so a tooltip inside it would be covered by the card after
    // it. The card rises above its neighbours while the pointer or focus is inside.
    await open(page, "/screener/SYN0001");
    const metrics = page.locator('section[aria-label="All metrics"]');
    await metrics.scrollIntoViewIfNeeded();
    // The metric name lowest on the card: its tooltip opens downward, past the card's bottom edge.
    const lowest = await metrics.locator("a[aria-describedby]").evaluateAll((links) => {
      let best = 0;
      links.forEach((a, i) => {
        if (a.getBoundingClientRect().bottom > links[best]!.getBoundingClientRect().bottom) best = i;
      });
      return best;
    });
    const name = metrics.locator("a[aria-describedby]").nth(lowest);
    await name.scrollIntoViewIfNeeded();
    await name.focus();
    const tip = page.locator(`[id="${await name.getAttribute("aria-describedby")}"]`);
    await expect(tip).toBeVisible();
    const covered = await tip.evaluate((el: HTMLElement) => {
      const r = el.getBoundingClientRect();
      const card = el.closest("section")!.getBoundingClientRect();
      // A tooltip ignores the pointer, so the browser would never name it as the thing at a point.
      // Let it take the pointer for the length of this check; nothing else about it changes.
      el.style.pointerEvents = "auto";
      // Three points along the tooltip's lower edge, the part that is past the card.
      const points = [0.2, 0.5, 0.8].map((f) => [r.left + r.width * f, Math.min(r.bottom - 3, window.innerHeight - 2)] as const);
      const hidden = points.filter(([x, y]) => !el.contains(document.elementFromPoint(x, y))).length;
      el.style.pointerEvents = "";
      return { pastCard: r.bottom > card.bottom, hidden };
    });
    expect(covered.pastCard).toBe(true); // otherwise this page no longer tests what it means to
    expect(covered.hidden).toBe(0);
  });

  test("a card under the pointer rises above its neighbours, never above the sticky Next steps bar", async ({ page }) => {
    await open(page, "/screener/SYN0001");
    const card = page.locator('section[aria-label="All metrics"]');
    const bar = page.getByRole("navigation", { name: "Next steps" });
    // Put the card's top a little way down the window: it is tall, so it runs on under the bar.
    await card.evaluate((el) => window.scrollTo(0, el.getBoundingClientRect().top + window.scrollY - 200));
    const box = (await bar.boundingBox())!;
    const cardBox = (await card.boundingBox())!;
    expect(cardBox.y + cardBox.height).toBeGreaterThan(box.y + box.height); // the card does pass under the bar
    await page.mouse.move(cardBox.x + cardBox.width / 2, 400);
    await expect(card).toHaveCSS("z-index", "1");
    const onTop = await page.evaluate(([x, y]) => Boolean(document.elementFromPoint(x!, y!)?.closest('nav[aria-label="Next steps"]')), [cardBox.x + 40, box.y + box.height / 2]);
    expect(onTop).toBe(true);
  });

  test.describe("at 390 wide", () => {
    test.use({ viewport: { width: 390, height: 844 } });
    for (const { path } of PAGES) {
      test(`${path}: every card has finished at the foot of the page`, async ({ page }) => {
        await open(page, path);
        await page.evaluate(() => window.scrollTo(0, document.documentElement.scrollHeight));
        await expect
          .poll(async () => (await opacities(page)).filter((r) => r.bottom > 0 && r.top < 844).every((r) => r.opacity === 1 && ["none", "0px"].includes(r.translate)))
          .toBe(true);
      });
    }
  });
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
