import { expect, test, type Page } from "@playwright/test";

// @perf (make perf; excluded from the default run). WT-62 step 8: the three heaviest pages outside
// Home, timed as docs/design/MOTION.md §11 and §13 time Home: a scripted scroll from top to bottom
// and back at 1440 × 900, device pixel ratio 2, with the pointer sweeping. Asserted on each page:
// the sky's own work averages under 4 ms a frame and never takes 8; the page holds 60 frames a
// second (55 here: headless timers jitter); no long task over 50 ms while scrolling. Also timed,
// and printed: how long the page takes to show its main content.
//
// Run it against a production build on a quiet machine, as e2e/sky-perf.spec.ts says:
//   NEXT_PUBLIC_GLINT_MOCK=1 npm run build && PORT=3062 NEXT_PUBLIC_GLINT_MOCK=1 npm run start
//   PORT=3062 GLINT_PERF=1 npx playwright test e2e/rollout-perf.spec.ts --workers 1

const AVG_BUDGET_MS = 4;
const WORST_BUDGET_MS = 8;
const MIN_FPS = 55;
const LONG_TASK_MS = 50;
const SCROLL_SECONDS = 6;

// Full Chromium, which draws with the GPU where there is one, as a reader's browser does. The
// default headless shell draws in software, and there the sky stands still (MOTION.md §11).
test.use({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2, channel: "chromium" });

// The pointer sweeps side to side over the as-of line under the top bar: it moves, so the sky
// leans and the dust drifts, and it rests on nothing that reacts. Swept over the page instead, it
// sets off the app's own hover work, which has nothing to do with scrolling or the sky and was
// measured apart (docs/decisions/WT-62.md): a screener row's preview, and a link's route prefetch.
const SWEEP = { top: 98, height: 26 } as const;

const PAGES: { name: string; path: string; ready: (page: Page) => Promise<void> }[] = [
  {
    name: "Research",
    path: "/research/SYN0001?mock=ok",
    ready: async (page) => {
      await expect(page.locator("figure[data-constellation]")).toBeVisible();
    },
  },
  {
    name: "Annual report",
    path: "/research/AAPL/filing?mock=ok",
    ready: async (page) => {
      await expect(page.getByRole("region", { name: "Details" })).toBeVisible();
    },
  },
  {
    name: "Screener",
    path: "/screener?mock=ok",
    ready: async (page) => {
      await expect(page.locator("tbody tr[data-index]").first()).toBeVisible();
    },
  },
];

interface Run {
  contentMs: number;
  frames: number;
  fps: number;
  frameP95: number;
  frameMax: number;
  skyAvg: number;
  skyMax: number;
  skyFrames: number;
  longTasks: number[];
  quality: number;
}

async function scroll(page: Page, target: (typeof PAGES)[number]): Promise<Run | null> {
  const t0 = Date.now();
  await page.goto(target.path);
  await target.ready(page);
  const contentMs = Date.now() - t0;
  await page.waitForFunction(() => (window.__glintSky?.state().drawn ?? 0) > 0);
  await page.waitForTimeout(4500); // loaded, hydrated, sky faded in, the load grace over
  if ((await page.evaluate(() => window.__glintSky!.state().mode)) !== "live") return null;
  const { top, height } = SWEEP;
  await page.mouse.move(400, top + height / 2);
  const sweep = (async () => {
    for (let i = 0; i < SCROLL_SECONDS * 8; i++) {
      await page.mouse.move(200 + ((i * 97) % 1000), top + ((i * 61) % height), { steps: 4 });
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
  const gaps = [...measured.gaps].sort((a, b) => a - b);
  const total = measured.gaps.reduce((a, b) => a + b, 0);
  const round = (v: number) => Math.round(v * 100) / 100;
  return {
    contentMs,
    frames: gaps.length,
    fps: round((gaps.length * 1000) / total),
    frameP95: round(gaps[Math.floor(gaps.length * 0.95)] ?? 0),
    frameMax: round(gaps.at(-1) ?? 0),
    skyAvg: round(sky.stats.avgMs),
    skyMax: round(sky.stats.maxMs),
    skyFrames: sky.stats.frames,
    longTasks: measured.long,
    quality: sky.state.quality,
  };
}

for (const target of PAGES) {
  test(`@perf scrolling ${target.name}: sky work under 4 ms a frame on average, 60 frames a second, no long task`, async ({ page }, testInfo) => {
    test.setTimeout(120_000);
    const run = await scroll(page, target);
    test.skip(run === null, "the sky is still here: this browser draws in software, so there is nothing to time");
    console.log(`rollout perf, ${target.name}: ${JSON.stringify(run)}`);
    await testInfo.attach(`rollout-perf-${target.name.toLowerCase().replace(/\s+/g, "-")}.json`, { body: JSON.stringify(run, null, 2), contentType: "application/json" });
    expect(run!.skyFrames).toBeGreaterThan(SCROLL_SECONDS * 40);
    expect(run!.skyAvg).toBeLessThan(AVG_BUDGET_MS);
    expect(run!.skyMax).toBeLessThan(WORST_BUDGET_MS);
    expect(run!.fps).toBeGreaterThanOrEqual(MIN_FPS);
    expect(run!.longTasks.filter((ms) => ms > LONG_TASK_MS)).toEqual([]);
    expect(run!.quality).toBe(0); // it never had to step down
  });
}
