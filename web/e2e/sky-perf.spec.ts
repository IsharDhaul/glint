import { expect, test, type Page } from "@playwright/test";

// @perf (make perf; excluded from the default run). The sky's budgets (docs/design/MOTION.md §11
// and §13): scripted scroll of the home page at 1440 × 900, device pixel ratio 2. Asserted: the
// sky's own work averages under 4 ms a frame and never takes 8; the page holds 60 frames a second
// (55 here: headless timers jitter); no long task over 50 ms while scrolling.
//
// Run it against a production build on a quiet machine (`next dev` is several times slower):
//   NEXT_PUBLIC_GLINT_MOCK=1 npm run build && PORT=3058 NEXT_PUBLIC_GLINT_MOCK=1 npm run start
//   PORT=3058 GLINT_PERF=1 npx playwright test e2e/sky-perf.spec.ts --workers 1
// The numbers are printed, and attached to the report as sky-perf.json.

const AVG_BUDGET_MS = 4;
const WORST_BUDGET_MS = 8;
const MIN_FPS = 55;
const LONG_TASK_MS = 50;
const SCROLL_SECONDS = 8;

// Full Chromium, which draws with the GPU where there is one, as a reader's browser does. The
// default headless shell draws in software, and there the sky stands still (MOTION.md §11).
test.use({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2, channel: "chromium" });

interface Run {
  cpu: number;
  frames: number;
  fps: number;
  frameP95: number;
  frameMax: number;
  skyAvg: number;
  skyMax: number;
  skyFrames: number;
  longTasks: number[];
  quality: number;
  canvas: [number, number];
  stars: number;
  dust: number;
}

/** Scroll Home from top to bottom and back over SCROLL_SECONDS, moving the pointer throughout. */
async function scrollHome(page: Page, cpu: number): Promise<Run> {
  const cdp = await page.context().newCDPSession(page);
  await page.goto("/?mock=ok");
  await page.waitForFunction(() => (window.__glintSky?.state().drawn ?? 0) > 0);
  await page.waitForTimeout(4500); // loaded, hydrated, sky faded in, the load grace over
  const mode = await page.evaluate(() => window.__glintSky!.state().mode);
  test.skip(mode !== "live", "the sky is still here: this browser draws in software, so there is nothing to time");
  await cdp.send("Emulation.setCPUThrottlingRate", { rate: cpu });
  await page.mouse.move(400, 300);
  // The pointer sweeps while the page scrolls: scroll, lean and dust all at work.
  const sweep = (async () => {
    for (let i = 0; i < SCROLL_SECONDS * 8; i++) {
      await page.mouse.move(200 + ((i * 97) % 1000), 150 + ((i * 61) % 600), { steps: 4 });
      await page.waitForTimeout(90);
    }
  })();
  const measured = await page.evaluate(
    (seconds) =>
      new Promise<{ gaps: number[]; long: number[] }>((resolve) => {
        const long: number[] = [];
        const observer = new PerformanceObserver((list) => {
          for (const entry of list.getEntries()) long.push(Math.round(entry.duration));
        });
        observer.observe({ entryTypes: ["longtask"] });
        window.__glintSky!.resetStats();
        const max = document.documentElement.scrollHeight - window.innerHeight;
        const gaps: number[] = [];
        const start = performance.now();
        let last = start;
        const tick = (now: number) => {
          gaps.push(now - last);
          last = now;
          const t = (now - start) / (seconds * 1000);
          if (t >= 1) {
            observer.disconnect();
            return resolve({ gaps: gaps.slice(1), long });
          }
          // Down and back up, eased at the turns like a hand on a trackpad.
          const phase = t < 0.5 ? t * 2 : (1 - t) * 2;
          window.scrollTo(0, max * (0.5 - 0.5 * Math.cos(Math.PI * phase)));
          requestAnimationFrame(tick);
        };
        requestAnimationFrame(tick);
      }),
    SCROLL_SECONDS,
  );
  await sweep;
  const sky = await page.evaluate(() => ({ stats: window.__glintSky!.stats(), state: window.__glintSky!.state() }));
  await cdp.send("Emulation.setCPUThrottlingRate", { rate: 1 });
  const gaps = [...measured.gaps].sort((a, b) => a - b);
  const total = measured.gaps.reduce((a, b) => a + b, 0);
  const round = (v: number) => Math.round(v * 100) / 100;
  return {
    cpu,
    frames: gaps.length,
    fps: round((gaps.length * 1000) / total),
    frameP95: round(gaps[Math.floor(gaps.length * 0.95)] ?? 0),
    frameMax: round(gaps.at(-1) ?? 0),
    skyAvg: round(sky.stats.avgMs),
    skyMax: round(sky.stats.maxMs),
    skyFrames: sky.stats.frames,
    longTasks: measured.long,
    quality: sky.state.quality,
    canvas: sky.state.canvas,
    stars: sky.state.stars,
    dust: sky.state.dust,
  };
}

test("@perf scrolling Home: sky work under 4 ms a frame on average, 60 frames a second, no long task", async ({ page }, testInfo) => {
  test.setTimeout(120_000);
  const run = await scrollHome(page, 1);
  console.log(`sky perf (this machine): ${JSON.stringify(run)}`);
  await testInfo.attach("sky-perf.json", { body: JSON.stringify(run, null, 2), contentType: "application/json" });
  expect(run.skyFrames).toBeGreaterThan(SCROLL_SECONDS * 40);
  expect(run.skyAvg).toBeLessThan(AVG_BUDGET_MS);
  expect(run.skyMax).toBeLessThan(WORST_BUDGET_MS);
  expect(run.fps).toBeGreaterThanOrEqual(MIN_FPS);
  expect(run.longTasks.filter((ms) => ms > LONG_TASK_MS)).toEqual([]);
  expect(run.quality).toBe(0); // it never had to step down
  expect(run.canvas[0] * run.canvas[1]).toBeLessThanOrEqual(4.6e6);
});

// A slower machine, approximated: Chrome's CPU throttle. The sky's own cost must stay inside its
// budget at 2× (roughly a 2020 laptop from this one) and its average even at 4×.
for (const cpu of [2, 4]) {
  test(`@perf scrolling Home at ${cpu}× CPU throttle: the sky's own work stays inside its average budget`, async ({ page }, testInfo) => {
    test.setTimeout(120_000);
    const run = await scrollHome(page, cpu);
    console.log(`sky perf (${cpu}× throttle): ${JSON.stringify(run)}`);
    await testInfo.attach(`sky-perf-${cpu}x.json`, { body: JSON.stringify(run, null, 2), contentType: "application/json" });
    expect(run.skyAvg).toBeLessThan(AVG_BUDGET_MS);
    if (cpu === 2) expect(run.skyMax).toBeLessThan(WORST_BUDGET_MS);
  });
}
