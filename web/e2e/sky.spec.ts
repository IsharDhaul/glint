import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

// The moving sky (WT-58, docs/design/MOTION.md). Home shows what every page gets by default; the
// dev page /dev/sky exercises what no page uses yet (the focus registry, <Reveal>, declared acts,
// the working-state API). The sky's own numbers come from window.__glintSky.

type Lean = { far: [number, number]; mid: [number, number]; near: [number, number] };
type State = { mode: string; work: string; active: number | null; stars: number; drawn: number; dust: number; quality: number; canvas: [number, number]; ratio: number; photos: number; travel: number };

const lean = (page: Page) => page.evaluate(() => window.__glintSky!.lean() as Lean);
const state = (page: Page) => page.evaluate(() => window.__glintSky!.state() as State);
const frames = (page: Page) => page.evaluate(() => window.__glintSky!.stats().frames);
const ready = (page: Page) => page.waitForFunction(() => (window.__glintSky?.state().drawn ?? 0) > 0);

// window.__glintSky and __glintSkyHold are declared by the engine (components/sky/engine.ts).
declare global {
  interface Window {
    __inFrameReads?: string[];
    __frames?: number;
  }
}

test.use({ viewport: { width: 1440, height: 900 } });

// These tests are about the moving sky, so they hold it live: a headless browser draws in software,
// where the sky would otherwise stand still, and a loaded CI machine would step it down mid-test
// (MOTION.md §11; both rules are unit-tested, and the first has its own test at the end of this file).
const HOLD = () => {
  window.__glintSkyHold = true;
};

/** How the settled frame is compared with the stored one: at most 40 pixels may differ, judged closely. */
const SETTLED = { maxDiffPixels: 40, threshold: 0.1 } as const;

/** The canvas's own pixels as a PNG, and how many of them are lit. */
const canvasPng = async (page: Page) => Buffer.from((await page.locator("canvas[data-sky-canvas]").evaluate((c: HTMLCanvasElement) => c.toDataURL("image/png"))).split(",")[1]!, "base64");
const litPixels = (page: Page) =>
  page.locator("canvas[data-sky-canvas]").evaluate((c: HTMLCanvasElement) => {
    const data = c.getContext("2d")!.getImageData(0, 0, c.width, c.height).data;
    let lit = 0;
    for (let i = 3; i < data.length; i += 4) if (data[i]! > 0) lit++;
    return lit;
  });

test.beforeEach(async ({ page }, testInfo) => {
  if (!testInfo.title.includes("software")) await page.addInitScript(HOLD);
});

test.describe("the sky", () => {
  test("is mounted once behind the page: a canvas, decoration only, nothing focusable", async ({ page }) => {
    const errors: string[] = [];
    page.on("console", (m) => m.type() === "error" && errors.push(m.text()));
    page.on("pageerror", (e) => errors.push(String(e)));
    // A page on the default act (Home declares its own since WT-59, with the Cliffs twice).
    await page.goto("/library?mock=ok");
    await ready(page);
    const sky = page.locator(".sky");
    await expect(sky).toHaveCount(1);
    await expect(sky).toHaveAttribute("aria-hidden", "true");
    await expect(page.locator("canvas[data-sky-canvas]")).toHaveCount(1);
    await expect(page.locator("html")).toHaveAttribute("data-sky", "live");
    const facts = await sky.evaluate((el) => ({
      focusable: el.querySelectorAll("a, button, input, select, textarea, [tabindex], [contenteditable]").length,
      pointer: getComputedStyle(el).pointerEvents,
      alts: [...el.querySelectorAll("img")].map((img) => img.getAttribute("alt")),
      behind: getComputedStyle(el).zIndex,
    }));
    expect(facts).toEqual({ focusable: 0, pointer: "none", alts: [""], behind: "-1" });
    const s = await state(page);
    expect(s.mode).toBe("live");
    expect(s.stars).toBeLessThanOrEqual(5200);
    expect(s.dust).toBeLessThanOrEqual(1100);
    expect(s.canvas[0] * s.canvas[1]).toBeLessThanOrEqual(4.6e6);
    // The Cliffs behind the header band, at data-page strength or less.
    const photo = page.locator('.sky-layer[data-sky-photo="cliffs"]');
    await expect(photo).toHaveCount(1);
    await expect.poll(async () => Number(await photo.evaluate((el) => getComputedStyle(el).opacity))).toBeGreaterThan(0.1);
    expect(Number(await photo.evaluate((el) => getComputedStyle(el).opacity))).toBeLessThanOrEqual(0.16);
    // WT-57's still layers stepped aside: one sky, not two.
    await expect(page.locator('[data-shade="header"] > .sky-photo').first()).toBeHidden();
    expect(errors).toEqual([]);
  });

  test("moving the cursor leans near, mid and far stars by different amounts, with lag and no snap", async ({ page }) => {
    await page.goto("/?mock=ok");
    await ready(page);
    await page.mouse.move(720, 450);
    await expect.poll(async () => Math.abs((await lean(page)).far[0])).toBeLessThan(0.5);
    // To the right edge in one jump, sampling the far layer on every frame until it has settled.
    await page.mouse.move(1439, 450);
    const path = await page.evaluate(
      () =>
        new Promise<number[]>((resolve) => {
          const seen: number[] = [];
          const start = performance.now();
          const tick = () => {
            seen.push((window.__glintSky!.lean() as { far: [number, number] }).far[0]);
            if (performance.now() - start < 3000) requestAnimationFrame(tick);
            else resolve(seen);
          };
          requestAnimationFrame(tick);
        }),
    );
    // No snap: by the first sample (a few frames after the jump) it is less than half way.
    // Lag: a third of a second in it is still not there.
    expect(path[0]!).toBeLessThan(35);
    expect(path[Math.round(path.length / 9)]!).toBeLessThan(60);
    // No overshoot, and never a step back: every sample is at least the one before and at most 70.
    for (let i = 1; i < path.length; i++) {
      expect(path[i]!).toBeGreaterThanOrEqual(path[i - 1]! - 1e-9);
      expect(path[i]!).toBeLessThanOrEqual(70 + 1e-9);
    }
    expect(path.at(-1)!).toBeGreaterThan(69.5);
    const settled = await lean(page);
    // Far most, near least (MOTION.md §4: 70, 40, 14 px), all toward the cursor.
    expect(settled.far[0]).toBeCloseTo(70, 0);
    expect(settled.mid[0]).toBeCloseTo(40, 0);
    expect(settled.near[0]).toBeCloseTo(14, 0);
    await page.mouse.move(0, 0);
    await expect.poll(async () => (await lean(page)).far[0], { timeout: 5000 }).toBeLessThan(-69.5);
    const other = await lean(page);
    expect(other.far[1]).toBeCloseTo(-70, 0);
    expect(other.near[1]).toBeCloseTo(-14, 0);
  });

  test("the canvas draws the lean: a star of each depth is lit where the pose puts it, before and after", async ({ page }) => {
    await page.goto("/?mock=ok");
    await ready(page);
    await page.mouse.move(720, 450);
    await page.waitForTimeout(2800); // past the fade-in, lean settled at the centre
    // Is the canvas lit at a device pixel (give or take one, for a two-pixel star)?
    const lit = (x: number, y: number) =>
      page.locator("canvas[data-sky-canvas]").evaluate(
        (c: HTMLCanvasElement, [px, py]) => {
          const data = c.getContext("2d")!.getImageData(px - 1, py - 1, 3, 3).data;
          let max = 0;
          for (let i = 3; i < data.length; i += 4) max = Math.max(max, data[i]!);
          return max;
        },
        [x, y] as const,
      );
    const stars = await page.evaluate(() => window.__glintSky!.sample());
    expect(stars.map((s) => s.depth)).toEqual([0, 1, 2]);
    for (const s of stars) expect(await lit(s.x, s.y)).toBeGreaterThan(20);
    const ratio = (await state(page)).ratio;

    await page.mouse.move(1439, 450);
    await expect.poll(async () => (await lean(page)).far[0], { timeout: 5000 }).toBeGreaterThan(69.9);
    await page.waitForTimeout(200);
    const want = [70, 40, 14];
    for (const s of stars) {
      const now = await page.evaluate((i) => window.__glintSky!.star(i), s.index);
      expect(now).not.toBeNull();
      // Each depth has moved by its own amount, toward the cursor, and the canvas is lit there.
      expect((now!.x - s.x) / ratio).toBeCloseTo(want[s.depth]!, 0);
      expect(now!.y).toBe(s.y);
      expect(await lit(now!.x, now!.y)).toBeGreaterThan(20);
    }
  });

  test("with no pointer the lean is 0: touch does not lean the sky", async ({ browser }) => {
    const context = await browser.newContext({ viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true });
    const page = await context.newPage();
    await page.addInitScript(HOLD);
    await page.goto("/?mock=ok");
    await ready(page);
    expect((await state(page)).mode).toBe("live");
    await page.touchscreen.tap(300, 400);
    await page.waitForTimeout(600);
    expect(await lean(page)).toEqual({ far: [0, 0], mid: [0, 0], near: [0, 0] });
    await context.close();
  });

  test("scrolling moves the photo slower than the page, and scrolling back reverses every scroll effect", async ({ page }) => {
    await page.goto("/dev/sky?mock=ok");
    await ready(page);
    await page.mouse.move(720, 450); // the centre: no lean, so only scroll moves things
    const photoY = () => page.locator('.sky-layer[data-sky-photo="cliffs"]').first().evaluate((el) => new DOMMatrixReadOnly(getComputedStyle(el).transform).m42);
    const reveal = page.getByTestId("reveal-screen");
    const opacity = () => reveal.evaluate((el) => Number(getComputedStyle(el).opacity));
    const top = await reveal.evaluate((el) => el.getBoundingClientRect().top + window.scrollY);

    await expect.poll(async () => Math.abs((await lean(page)).far[0])).toBeLessThan(0.5);
    const y0 = await photoY();
    expect(await opacity()).toBe(0); // below the first window: not shown yet

    // Bring the reveal 135 px into the window: half of its 270 px (30% of 900).
    await page.evaluate((y) => window.scrollTo(0, y), top - 900 + 135);
    await expect.poll(opacity).toBeGreaterThan(0.4);
    expect(await opacity()).toBeLessThan(0.6);
    const scrolled = top - 900 + 135;
    await expect.poll(photoY).toBeCloseTo(y0 - scrolled * 0.55, 0); // the header's photo moves 0.55 px per px

    await page.evaluate((y) => window.scrollTo(0, y), top);
    await expect.poll(opacity).toBe(1);

    // And back: everything returns to where it was.
    await page.evaluate((y) => window.scrollTo(0, y), top - 900 + 135);
    await expect.poll(opacity).toBeLessThan(0.6);
    expect(await opacity()).toBeGreaterThan(0.4);
    await page.evaluate(() => window.scrollTo(0, 0));
    await expect.poll(opacity).toBe(0);
    await expect.poll(photoY).toBeCloseTo(y0, 0);
  });

  test("a reveal reaches 1 at the page's end, and the first window never waits", async ({ page }) => {
    await page.goto("/dev/sky?mock=ok");
    await ready(page);
    await page.evaluate(() => window.scrollTo(0, document.documentElement.scrollHeight));
    for (const name of ["one", "two", "three"]) {
      await expect.poll(() => page.getByTestId(`reveal-last-${name}`).evaluate((el) => Number(getComputedStyle(el).opacity))).toBe(1);
    }
    // Only opacity and translate ever change on a reveal.
    const style = await page.getByTestId("reveal-last-one").evaluate((el) => ({ translate: getComputedStyle(el).translate, transform: getComputedStyle(el).transform }));
    expect(["none", "0px"]).toContain(style.translate);
    expect(style.transform).toBe("none");
  });

  test("points at the hovered exhibit, else the one nearest the centre; keyboard focus counts as hover", async ({ page }) => {
    await page.goto("/dev/sky?mock=ok");
    await ready(page);
    const one = page.getByTestId("exhibit-Exhibit one");
    const two = page.getByTestId("exhibit-Exhibit two");
    const lit = (el: typeof one) => el.locator("p").first().evaluate((p) => Number(getComputedStyle(p).opacity));
    await page.mouse.move(5, 450); // over nothing
    // Centre exhibit two in the window: nothing hovered, so the nearest to the centre is active.
    await two.evaluate((el) => window.scrollTo(0, el.getBoundingClientRect().top + window.scrollY - 264));
    await expect.poll(() => lit(two)).toBe(1);
    expect(await lit(one)).toBe(0.35);
    const active = (await state(page)).active;
    expect(active).not.toBeNull();
    // Hover beats centre: bring exhibit one on screen too and put the pointer on it.
    await page.setViewportSize({ width: 1440, height: 1900 });
    await one.evaluate((el) => window.scrollTo(0, el.getBoundingClientRect().top + window.scrollY - 1200));
    await one.hover();
    await expect.poll(() => lit(one)).toBe(1);
    expect(await lit(two)).toBe(0.35);
    // Keyboard: focus inside exhibit two, pointer away from both.
    await page.mouse.move(5, 5);
    await two.getByRole("button").focus();
    await expect.poll(() => lit(two)).toBe(1);
  });

  test("the working-state API: sent, streaming, done (back to idle by itself), failed", async ({ page }) => {
    await page.goto("/dev/sky?mock=ok");
    await ready(page);
    const set = (name: string) => page.getByRole("group", { name: "Working state" }).getByRole("button", { name, exact: true }).click();
    expect((await state(page)).work).toBe("idle");
    await set("sent");
    expect((await state(page)).work).toBe("sent");
    await expect(page.getByTestId("work-text")).toContainText("Sent"); // the text always says it
    await set("streaming");
    expect((await state(page)).work).toBe("streaming");
    await set("done");
    expect((await state(page)).work).toBe("done");
    await expect.poll(async () => (await state(page)).work, { timeout: 3000 }).toBe("idle");
    await set("sent");
    await set("failed");
    expect((await state(page)).work).toBe("failed");
    await set("idle");
    expect((await state(page)).work).toBe("idle");
  });

  test("a page's declared acts bring their photos; the default is the Cliffs behind the header", async ({ page }) => {
    await page.goto("/dev/sky?mock=ok");
    await ready(page);
    await expect.poll(async () => (await state(page)).photos).toBe(5);
    const names = await page.locator(".sky-layer").evaluateAll((els) => els.map((el) => `${el.getAttribute("data-sky-photo")}:${el.getAttribute("data-side")}`));
    expect(names).toEqual(["cliffs:top", "orion:left", "lagoon:right", "cluster:left", "cliffs:bottom"]);
    // Only transform and opacity are animated on a layer; no photo is over its strength.
    for (const o of await page.locator(".sky-layer").evaluateAll((els) => els.map((el) => Number(getComputedStyle(el).opacity)))) expect(o).toBeLessThanOrEqual(0.16);
    await page.goto("/dev/sky?mock=ok&acts=default");
    await ready(page);
    await expect.poll(async () => (await state(page)).photos).toBe(1);
    await expect(page.locator(".sky-layer")).toHaveAttribute("data-sky-photo", "cliffs");
  });

  test("survives a route change, and the field eases 24 px in the direction of travel", async ({ page }) => {
    const errors: string[] = [];
    page.on("console", (m) => m.type() === "error" && errors.push(m.text()));
    await page.goto("/library?mock=ok");
    await ready(page);
    await page.locator("canvas[data-sky-canvas]").evaluate((c) => ((c as HTMLCanvasElement & { __mark?: number }).__mark = 58));
    const before = await frames(page);
    await page.getByRole("navigation").first().getByRole("link", { name: "Fund", exact: true }).click();
    await expect(page).toHaveURL(/\/fund/);
    // The same canvas element, still drawing: the sky was not remounted.
    expect(await page.locator("canvas[data-sky-canvas]").evaluate((c) => (c as HTMLCanvasElement & { __mark?: number }).__mark)).toBe(58);
    await expect.poll(() => frames(page)).toBeGreaterThan(before);
    expect((await state(page)).travel).toBe(24); // forward goes right
    await page.goBack();
    await expect(page).toHaveURL(/\/library/);
    await expect.poll(async () => (await state(page)).travel).toBe(0); // back goes left
    expect(await page.locator("canvas[data-sky-canvas]").evaluate((c) => (c as HTMLCanvasElement & { __mark?: number }).__mark)).toBe(58);
    expect(errors).toEqual([]);
  });

  test("an idle sky draws about 20 times a second; a moving cursor brings it back to every frame", async ({ page }) => {
    await page.goto("/about?mock=ok");
    await ready(page);
    await page.mouse.move(700, 400);
    await page.waitForTimeout(3500); // the lean has settled: only twinkle and drift are left
    const drawnIn = async (ms: number) => {
      const before = await frames(page);
      await page.waitForTimeout(ms);
      return (await frames(page)) - before;
    };
    const idle = await drawnIn(1000);
    expect(idle).toBeGreaterThanOrEqual(12);
    expect(idle).toBeLessThanOrEqual(30);
    // The cursor sweeps for a second: the lean is under way, so every frame is drawn.
    const before = await frames(page);
    for (let i = 0; i < 10; i++) await page.mouse.move(100 + i * 120, 300 + (i % 2) * 200, { steps: 6 });
    await page.waitForTimeout(600);
    expect((await frames(page)) - before).toBeGreaterThan(idle + 15);
  });

  test("a working state set while the page mounts, before the sky has started, is kept", async ({ page }) => {
    // The dev page calls setWork in a mount effect here; a child's effect runs before the provider's.
    await page.goto("/dev/sky?mock=ok&work=streaming");
    await ready(page);
    await expect.poll(async () => (await state(page)).work).toBe("streaming");
    await expect(page.getByTestId("work-text")).toContainText("Streaming");
  });

  test("only a change of path crossfades the page: a change of query does not", async ({ page }) => {
    await page.addInitScript(() => {
      const w = window as Window & { __crossfades?: number };
      w.__crossfades = 0;
      const start = document.startViewTransition?.bind(document);
      if (!start) return;
      document.startViewTransition = ((arg: never) => {
        const vt = start(arg);
        void vt.ready.then(() => {
          if (document.getAnimations().some((a) => (a as CSSAnimation).animationName === "sky-page-in")) w.__crossfades!++;
        });
        return vt;
      }) as typeof document.startViewTransition;
    });
    const crossfades = () => page.evaluate(() => (window as Window & { __crossfades?: number }).__crossfades ?? -1);
    await page.goto("/dev/sky?mock=ok");
    await ready(page);
    test.skip((await page.evaluate(() => typeof document.startViewTransition)) !== "function", "no view transitions here: the route changes instantly");
    // The same path with another query: the page updates in a transition, and must not fade.
    await page.getByRole("link", { name: "Default acts" }).click();
    await expect(page).toHaveURL(/acts=default/);
    await expect.poll(async () => (await state(page)).photos).toBe(1);
    await page.waitForTimeout(400);
    expect(await crossfades()).toBe(0);
    // Another path: one crossfade.
    await page.getByRole("navigation").first().getByRole("link", { name: "Library", exact: true }).click();
    await expect(page).toHaveURL(/\/library/);
    await expect.poll(crossfades).toBe(1);
  });

  test("pauses while the tab is hidden", async ({ page }) => {
    await page.goto("/?mock=ok");
    await ready(page);
    const hide = (hidden: boolean) =>
      page.evaluate((h) => {
        Object.defineProperty(document, "visibilityState", { value: h ? "hidden" : "visible", configurable: true });
        document.dispatchEvent(new Event("visibilitychange"));
      }, hidden);
    await hide(true);
    expect((await state(page)).mode).toBe("paused");
    const stopped = await frames(page);
    await page.waitForTimeout(300);
    expect(await frames(page)).toBe(stopped);
    await hide(false);
    expect((await state(page)).mode).toBe("live");
    await expect.poll(() => frames(page)).toBeGreaterThan(stopped);
  });
});

test.describe("the frame loop reads no layout", () => {
  // Every layout read made while a requestAnimationFrame callback is running is recorded. The
  // sky's loop is one such callback (it runs inside Motion's frame), so a read from it lands here.
  const TRAP = () => {
    window.__inFrameReads = [];
    window.__frames = 0;
    let inFrame = false;
    const raf = window.requestAnimationFrame.bind(window);
    window.requestAnimationFrame = (cb) =>
      raf((t) => {
        inFrame = true;
        window.__frames!++;
        try {
          cb(t);
        } finally {
          inFrame = false;
        }
      });
    const note = (name: string) => {
      if (inFrame) window.__inFrameReads!.push(`${name}\n${new Error().stack?.split("\n").slice(2, 7).join("\n")}`);
    };
    const wrapMethod = (proto: object, name: string) => {
      const orig = (proto as Record<string, (...a: unknown[]) => unknown>)[name]!;
      (proto as Record<string, unknown>)[name] = function (this: unknown, ...args: unknown[]) {
        note(name);
        return orig.apply(this, args);
      };
    };
    const wrapGetter = (proto: object, name: string) => {
      const d = Object.getOwnPropertyDescriptor(proto, name);
      if (!d?.get) return;
      Object.defineProperty(proto, name, {
        ...d,
        get() {
          note(name);
          return d.get!.call(this);
        },
      });
    };
    wrapMethod(Element.prototype, "getBoundingClientRect");
    wrapMethod(Element.prototype, "getClientRects");
    for (const name of ["offsetWidth", "offsetHeight", "offsetTop", "offsetLeft"]) wrapGetter(HTMLElement.prototype, name);
    for (const name of ["clientWidth", "clientHeight", "scrollHeight", "scrollWidth"]) wrapGetter(Element.prototype, name);
  };

  async function exercise(page: Page) {
    await ready(page);
    const height = await page.evaluate(() => document.documentElement.scrollHeight);
    for (let i = 0; i <= 24; i++) {
      await page.mouse.move(100 + ((i * 53) % 1200), 100 + ((i * 31) % 700));
      await page.mouse.wheel(0, i < 12 ? height / 12 : -height / 12);
      await page.waitForTimeout(60);
    }
    await page.waitForTimeout(400);
  }

  test("on the dev page: scroll, pointer, focus boxes, reveals and work states make no layout read inside a frame", async ({ page }) => {
    await page.addInitScript(TRAP);
    await page.goto("/dev/sky?mock=ok");
    await ready(page);
    await page.getByRole("group", { name: "Working state" }).getByRole("button", { name: "streaming", exact: true }).click();
    await exercise(page);
    const result = await page.evaluate(() => ({ reads: window.__inFrameReads!, frames: window.__frames!, sky: window.__glintSky!.stats().frames }));
    expect(result.frames).toBeGreaterThan(60);
    expect(result.sky).toBeGreaterThan(60);
    expect(result.reads).toEqual([]);
  });

  test("on Home: the same, while scrolling the whole page", async ({ page }) => {
    await page.addInitScript(TRAP);
    await page.goto("/?mock=ok");
    await exercise(page);
    const result = await page.evaluate(() => ({ reads: window.__inFrameReads!, sky: window.__glintSky!.stats().frames }));
    expect(result.sky).toBeGreaterThan(60);
    expect(result.reads).toEqual([]);
  });

  test("the trap works: a layout read inside a frame is caught", async ({ page }) => {
    await page.addInitScript(TRAP);
    await page.goto("/dev/sky?mock=ok");
    await ready(page);
    const caught = await page.evaluate(
      () =>
        new Promise<string[]>((resolve) => {
          requestAnimationFrame(() => {
            document.body.getBoundingClientRect();
            void document.body.offsetHeight;
            resolve(window.__inFrameReads!.map((r) => r.split("\n")[0]!));
          });
        }),
    );
    expect(caught).toEqual(["getBoundingClientRect", "offsetHeight"]);
  });
});

test.describe("reduced motion", () => {
  test("system setting: one settled frame, final states, no lean, and the canvas matches the stored screenshot", async ({ page }, testInfo) => {
    await page.emulateMedia({ reducedMotion: "reduce" });
    // A page on the default act: one photo at 0.14 (Home declares its own acts since WT-59).
    await page.goto("/library?mock=ok");
    await ready(page);
    await expect(page.locator("html")).toHaveAttribute("data-sky", "still");
    expect((await state(page)).mode).toBe("still");
    // The pointer and the page move; the sky does not.
    await page.mouse.move(1400, 100);
    await page.mouse.wheel(0, 600);
    await page.waitForTimeout(500);
    expect(await frames(page)).toBe(0);
    expect(await lean(page)).toEqual({ far: [0, 0], mid: [0, 0], near: [0, 0] });
    // The photo is in its final state: in the page (it scrolls with it natively), full strength, no growth or turn.
    const photo = page.locator(".sky-page .sky-layer");
    await expect(photo).toHaveCount(1);
    await expect(page.locator(".sky-view .sky-layer")).toHaveCount(0);
    const pose = await photo.evaluate((el) => {
      const m = new DOMMatrixReadOnly(getComputedStyle(el).transform);
      return { opacity: Number(getComputedStyle(el).opacity), a: m.a, b: m.b, d: m.d, x: m.m41 };
    });
    expect(pose).toEqual({ opacity: 0.14, a: 1, b: 0, d: 1, x: 0 });
    // The settled frame itself: the canvas's own pixels, the same on every load and every machine.
    await page.evaluate(() => window.scrollTo(0, 0));
    const png = await canvasPng(page);
    testInfo.snapshotSuffix = ""; // one stored frame for every platform: squares on whole pixels, no text
    // The frame is a few thousand lit pixels on a transparent canvas, so the comparison is strict:
    // at most 40 pixels may differ, each judged closely. A blank or shifted field fails.
    expect(png).toMatchSnapshot("sky-settled-1440x900.png", SETTLED);
    expect(await litPixels(page)).toBeGreaterThan(2000);
    // And it is the same frame after a reload.
    await page.reload();
    await ready(page);
    expect((await canvasPng(page)).equals(png)).toBe(true);
  });

  test("reveals show their end state and the working state moves nothing", async ({ page }) => {
    await page.emulateMedia({ reducedMotion: "reduce" });
    await page.goto("/dev/sky?mock=ok");
    await ready(page);
    for (const id of ["reveal-screen", "reveal-read", "reveal-last-three"]) {
      expect(await page.getByTestId(id).evaluate((el) => getComputedStyle(el).opacity)).toBe("1");
    }
    await page.getByRole("group", { name: "Working state" }).getByRole("button", { name: "sent", exact: true }).click();
    await expect(page.getByTestId("work-text")).toContainText("Sent"); // the text still says it
    expect((await state(page)).work).toBe("sent"); // recorded
    await page.waitForTimeout(300);
    expect(await frames(page)).toBe(0); // and nothing moved
  });

  test("the Settings toggle does the same for people who have not set it in the system, and sticks", async ({ page }, testInfo) => {
    await page.goto("/settings?mock=ok");
    await ready(page);
    expect((await state(page)).mode).toBe("live");
    // Let the sky move first: scroll, lean, dust adrift. The toggle must still land on the one settled frame.
    await page.mouse.move(1300, 200);
    await page.mouse.wheel(0, 300);
    await page.waitForTimeout(1200);
    await page.evaluate(() => window.scrollTo(0, 0));
    const toggle = page.getByRole("switch", { name: "Reduce motion" });
    await expect(toggle).toHaveAttribute("aria-checked", "false");
    await toggle.click();
    await expect(toggle).toHaveAttribute("aria-checked", "true");
    await expect(page.locator("html")).toHaveAttribute("data-motion", "reduce");
    await expect(page.locator("html")).toHaveAttribute("data-sky", "still");
    await expect.poll(async () => (await state(page)).mode).toBe("still");
    const stopped = await frames(page);
    await page.mouse.move(1400, 100);
    await page.waitForTimeout(400);
    expect(await frames(page)).toBe(stopped);
    expect(await lean(page)).toEqual({ far: [0, 0], mid: [0, 0], near: [0, 0] });
    // The same stored frame as under the system setting, though this sky had been moving.
    testInfo.snapshotSuffix = "";
    expect(await canvasPng(page)).toMatchSnapshot("sky-settled-1440x900.png", SETTLED);
    // It stills CSS too, as the system setting does.
    expect(await toggle.evaluate((el) => getComputedStyle(el).transitionDuration)).toBe("0s");
    // It sticks, and applies before the first paint of the next load.
    await page.reload();
    await expect(page.locator("html")).toHaveAttribute("data-motion", "reduce");
    await expect(page.locator("html")).toHaveAttribute("data-sky", "still");
    await ready(page);
    expect(await frames(page)).toBe(0);
    await expect(page.getByRole("switch", { name: "Reduce motion" })).toHaveAttribute("aria-checked", "true");
    // Off again: the sky moves, and it is there at once: it does not fade in again from nothing.
    await page.getByRole("switch", { name: "Reduce motion" }).click();
    await expect(page.locator("html")).not.toHaveAttribute("data-motion", "reduce");
    await expect.poll(async () => (await state(page)).mode).toBe("live");
    await expect.poll(() => frames(page)).toBeGreaterThan(2);
    expect(await litPixels(page)).toBeGreaterThan(2000);
  });
});

test.describe("the sky is never straight behind a real figure", () => {
  // DUNE.md §3: a surface is 86% over the sky. Every figure (an element with the `num` class that
  // holds a digit) must have that much shade between it and the sky: a card or a well it sits on,
  // or the veil under the body of a page that has not opened its body. In a header band, where
  // WT-57 put text on the sky, it must carry the band's text shade or sit on a chip.
  const unshaded = (page: Page) =>
    page.evaluate(() => {
      const alphaOf = (c: string): number => {
        if (!c || c === "transparent") return 0;
        const m = /\/\s*([\d.]+%?)\s*\)$/.exec(c) ?? /rgba\([^)]*,\s*([\d.]+)\)$/.exec(c);
        if (!m) return 1;
        return m[1]!.endsWith("%") ? Number.parseFloat(m[1]!) / 100 : Number.parseFloat(m[1]!);
      };
      const sky = document.querySelector<HTMLElement>(".sky")!;
      const veil = document.querySelector<HTMLElement>(".sky-veil")!;
      const veiled = sky.dataset.body === "veiled" && getComputedStyle(veil).display !== "none";
      // The veil is at full strength 40 px below where it starts.
      const full = veil.getBoundingClientRect().top + window.scrollY + 40;
      const out: string[] = [];
      for (const el of document.querySelectorAll<HTMLElement>(".num")) {
        if (!/\d/.test(el.textContent ?? "") || el.getClientRects().length === 0) continue;
        if (el.closest(".sky, [data-synthetic-banner], [role='dialog'], [data-popover]")) continue;
        let shade = 0;
        for (let node: HTMLElement | null = el; node && node !== document.body; node = node.parentElement) shade = Math.max(shade, alphaOf(getComputedStyle(node).backgroundColor));
        if (shade >= 0.85) continue;
        const top = el.getBoundingClientRect().top + window.scrollY;
        const band = el.closest("[data-sky-header]");
        if (band) {
          if (el.closest(".sky-text") || shade >= 0.6) continue;
        } else if (veiled && top >= full - 1) continue;
        out.push(`${(el.textContent ?? "").trim().slice(0, 30)} (shade ${shade.toFixed(2)}, ${band ? "in the header band" : "in the body"})`);
      }
      return { veiled, out };
    });

  // Pages that have put every figure on a card or a well and opened their body: Home with its acts
  // (WT-59), the rest with useSkyOpen (WT-62). The others keep the veil until they do.
  // Still veiled: the screener list (two loose counts, and WT-62 changes nothing there) and About
  // (a page of prose with no cards).
  const OPEN = new Set(["/", "/research/SYN0001", "/research/AAPL/filing", "/pitches", "/pitches/mock-pitch-long", "/library", "/screener/SYN0001", "/fund", "/saved", "/settings", "/presets", "/metrics", "/lab"]);
  for (const path of ["/settings", "/research/SYN0001", "/research/AAPL/filing", "/pitches", "/pitches/mock-pitch-long", "/library", "/saved", "/presets", "/screener", "/screener/SYN0001", "/metrics", "/lab", "/about", "/fund", "/"]) {
    test(`${path}: every figure has a card, a well, the body's veil or the band's text shade behind it`, async ({ page }) => {
      await page.goto(`${path}?mock=ok`);
      await ready(page);
      await page.waitForLoadState("networkidle");
      await expect(page.locator("[data-sky-header]")).toHaveCount(1); // every page has a header band (/metrics since WT-62)
      const result = await unshaded(page);
      expect(result.veiled).toBe(!OPEN.has(path));
      expect(result.out).toEqual([]);
    });
  }

  test("the veil starts at the foot of the header band, at a card's 86%, and the header keeps the full sky", async ({ page }) => {
    await page.goto("/about?mock=ok"); // a page that has not opened its body (Settings, used here before, has since WT-62)
    await ready(page);
    await expect(page.locator("[data-sky-header]")).toHaveCount(1);
    const facts = await page.evaluate(() => {
      const veil = document.querySelector<HTMLElement>(".sky-veil")!;
      const band = document.querySelector<HTMLElement>("[data-sky-header]")!;
      return { veilTop: Math.round(veil.getBoundingClientRect().top + window.scrollY), bandFoot: Math.round(band.getBoundingClientRect().bottom + window.scrollY), image: getComputedStyle(veil).backgroundImage };
    });
    expect(facts.veilTop).toBe(facts.bandFoot - 40);
    expect(facts.image).toContain("/ 0.86)"); // the ground at 86%
  });

  test("a page that declares its acts opens its body to the sky", async ({ page }) => {
    await page.goto("/dev/sky?mock=ok");
    await ready(page);
    await expect(page.locator(".sky")).toHaveAttribute("data-body", "open");
    await expect(page.locator(".sky-veil")).toBeHidden();
    await page.goto("/dev/sky?mock=ok&acts=default");
    await ready(page);
    await expect(page.locator(".sky")).toHaveAttribute("data-body", "veiled");
    await expect(page.locator(".sky-veil")).toBeVisible();
  });
});

test.describe("a device that cannot move the sky", () => {
  test("a browser that draws in software gets the still sky from the start", async ({ page }) => {
    await page.goto("/?mock=ok");
    await ready(page);
    const renderer = await page.evaluate(() => {
      const gl = document.createElement("canvas").getContext("webgl");
      const info = gl?.getExtension("WEBGL_debug_renderer_info");
      return gl ? String(gl.getParameter(info ? info.UNMASKED_RENDERER_WEBGL : gl.RENDERER)) : "";
    });
    test.skip(!/swiftshader|llvmpipe|softpipe|software|basic render/i.test(renderer), `this browser draws with a GPU (${renderer})`);
    await expect.poll(async () => (await state(page)).mode).toBe("still");
    await expect(page.locator("html")).toHaveAttribute("data-sky", "still");
    await page.mouse.move(1400, 100);
    await page.waitForTimeout(400);
    expect(await frames(page)).toBe(0); // the loop never ran
    expect(await lean(page)).toEqual({ far: [0, 0], mid: [0, 0], near: [0, 0] });
    // The system setting is untouched: this is the device, not the person.
    await expect(page.locator("html")).not.toHaveAttribute("data-motion", "reduce");
  });
});

test.describe("axe, with the sky on", () => {
  async function scan(page: Page, label: string) {
    const res = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
    const bad = res.violations.filter((v) => v.impact === "serious" || v.impact === "critical");
    const summary = bad.map((v) => `${v.id} (${v.impact}): ${v.help}\n  ${v.nodes.slice(0, 3).map((n) => n.target.join(" ")).join("\n  ")}`);
    expect(summary, `${label}\n${summary.join("\n")}`).toEqual([]);
    // Nothing in the sky is exposed or focusable.
    expect(await page.locator(".sky").evaluate((el) => el.querySelectorAll("a, button, input, [tabindex]").length)).toBe(0);
  }

  for (const size of [
    { name: "1440", viewport: { width: 1440, height: 900 } },
    { name: "390", viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true },
  ]) {
    test(`clean at ${size.name}: Home, the dev page and Settings`, async ({ browser }) => {
      test.setTimeout(90_000);
      const context = await browser.newContext(size);
      const page = await context.newPage();
      await page.addInitScript(HOLD);
      for (const path of ["/?mock=ok", "/dev/sky?mock=ok", "/settings?mock=ok"]) {
        await page.goto(path);
        await ready(page);
        await page.waitForTimeout(2600); // the sky has faded in: scan what a reader sees
        await scan(page, `${size.name} ${path}`);
      }
      await context.close();
    });
  }
});
