import { expect, test, type Page } from "@playwright/test";

test("screener layout: banner, as-of line, universe, sieve, results, drawer", async ({ page }) => {
  await page.goto("/screener?mock=ok");
  await expect(page.getByTestId("synthetic-banner")).toHaveText("Synthetic data: these are not real companies");
  await expect(page.getByText(/Filings as of .* ET\. Prices at the close of/)).toBeVisible();
  // The universe sits behind one control; the excluded count is always visible beside it.
  await expect(page.getByText(/^\d+ excluded$/)).toBeVisible();
  await page.getByRole("button", { name: /^Universe \d+ rules/ }).click();
  const rules = page.getByRole("list", { name: "Universe" });
  await expect(rules).toContainText("Operating companies only");
  await expect(rules).toContainText("Trades at least $1M a day");
  await expect(rules.getByRole("img", { name: /^Locked: Glint only screens companies whose filings include XBRL/ })).toBeVisible();
  await rules.getByRole("button", { name: "Remove universe rule: Trades at least $1M a day" }).click();
  await expect(rules).not.toContainText("Trades at least");
  await page.keyboard.press("Escape");
  await expect(rules).toBeHidden();
  await expect(page.getByRole("list", { name: /Sieve/ })).toContainText("Universe");

  const firstRow = page.locator("tbody tr").first();
  await expect(firstRow).toContainText("SYN");
  await firstRow.click();
  await expect(page.getByRole("dialog")).toContainText("Synthetic Co");
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog")).toBeHidden();
});

test("the universe panel splits the excluded count by rule, and the parts add up (principle 6)", async ({ page }) => {
  await page.goto("/screener?mock=ok");
  const total = page.getByText(/^[\d,]+ excluded$/);
  await expect(total).toBeVisible();
  const excluded = Number((await total.textContent())!.replace(/\D/g, ""));
  await page.getByRole("button", { name: /^Universe \d+ rules/ }).click();
  const rules = page.getByRole("list", { name: "Universe" });
  const counts = rules.locator("[data-removed-by]");
  await expect(counts.first()).toHaveText(/^[\d,]+ left out$/);
  await expect(rules.locator('[data-removed-by="exchanges"]')).toBeVisible();
  // The scope line is not a rule the API counts.
  await expect(rules.getByRole("listitem").filter({ hasText: "US companies that file with the SEC" }).locator("[data-removed-by]")).toHaveCount(0);
  const parts = (await counts.allTextContents()).map((t) => Number(t.replace(/\D/g, "")));
  expect(parts.reduce((a, b) => a + b, 0)).toBe(excluded);
  await expect(page.locator("#universe-chips + p")).toContainText("counted under the first rule it fails");
});

test("a preset loads its filters, sieve steps and ranking", async ({ page }) => {
  await page.goto("/screener?mock=ok");
  await page.getByRole("button", { name: "Presets" }).click();
  await page.getByRole("menuitem", { name: /Quality compounders/ }).click();
  await expect(page.getByRole("heading", { name: "Quality compounders" })).toBeVisible();
  await expect(page.getByRole("list", { name: /Sieve/ })).toContainText("ROIC ≥ 15.0%");
  await expect(page.getByRole("region", { name: "Ranked by" })).toContainText("ROIC");
  await expect(page.getByText(/Near misses/)).toBeVisible();
});

test("API down and no build show their states", async ({ page }) => {
  await page.goto("/screener?mock=down");
  await expect(page.getByRole("alert").filter({ hasText: "Can't reach the Glint API" }).first()).toBeVisible();
  await page.goto("/screener?mock=nobuild");
  await expect(page.getByRole("alert").filter({ hasText: "glint refresh" }).first()).toBeVisible();
  await page.goto("/screener?mock=ok");
});

// ---------------------------------------------------------------------------------------------
// Home (WT-59): a prompt that routes, four exhibits that grow under the cursor (MOTION.md §7),
// three figures from the build. Mock mode has no Adobe, so the company search and the pitch list
// are answered for "Adobe" by a fetch patch installed before the page's own scripts run; every
// other request goes to mock mode as usual.

const ADOBE = () => {
  const real = window.fetch.bind(window);
  const urlOf = (input: RequestInfo | URL) => new URL(input instanceof Request ? input.url : String(input), location.href);
  window.fetch = async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = urlOf(input);
    const method = (input instanceof Request ? input.method : init?.method) ?? "GET";
    if (method === "GET" && url.pathname.endsWith("/api/search")) {
      const q = (url.searchParams.get("q") ?? "").toLowerCase();
      if (q === "adobe" || q === "adbe")
        return Response.json({
          build_id: "synthetic",
          query: q,
          results: [{ cik: "0000796343", ticker: "ADBE", name: "ADOBE INC.", exchange: "Nasdaq", sector: "Information Technology", kind: "operating", match: q === "adbe" ? "exact" : "name_prefix", score: 1 }],
        });
    }
    if (method === "GET" && url.pathname.endsWith("/api/pitches")) {
      const body = await (await real(input, init)).json();
      body.pitches.push({ id: "mock-pitch-long", report_id: "stub", ticker: "ADBE", direction: "long", created_at: "2026-01-03T00:00:00Z" });
      return Response.json(body);
    }
    return real(input, init);
  };
};

/** Requests that could start a model or write anything: any /api call that isn't a GET, bar the screener's read. */
function watchWrites(page: Page) {
  const writes: string[] = [];
  page.on("request", (r) => {
    const url = new URL(r.url());
    if (!url.pathname.startsWith("/api/") || r.method() === "GET") return;
    if (`${r.method()} ${url.pathname}` !== "POST /api/screen") writes.push(`${r.method()} ${url.pathname}`);
  });
  return writes;
}

/** The screener loads a preset, then writes its own state into the URL (?s=), so either form is the preset. */
const PRESET_URL = /\/screener\?(preset=quality-compounders$|s=)/;

/** Where an example lands, and the page's heading there. */
const landed = async (page: Page, where: RegExp) => {
  await expect(page).toHaveURL(where, { timeout: 15_000 });
  if (where === PRESET_URL) await expect(page.getByRole("heading", { level: 1 })).toHaveText("Quality compounders");
};

const EXAMPLES: [string, RegExp, string][] = [
  ["Find quality compounders under 20x earnings", PRESET_URL, "Opens the screener with Quality compounders. “under 20x earnings” isn’t applied"],
  ["What protects Adobe's margin?", /\/research\/ADBE$/, "Opens Adobe’s research report."],
  ["Pitch Adobe long, ten slides", /\/pitches\/mock-pitch-long$/, "Opens the long pitch for Adobe."],
  ["Should the fund buy Adobe?", /\/fund\/room\?ticker=ADBE&action=buy$/, "Opens the agent room with Adobe to buy. Nothing starts until you start it."],
];

test.describe("home", () => {
  test.beforeEach(async ({ page }) => {
    await page.addInitScript(ADOBE);
  });

  test("the hero: line above, headline, lead with the build's count, the bar and four examples, all in the HTML", async ({ page, request }) => {
    const html = await (await request.get("/?mock=ok")).text();
    for (const text of ["Your own Analyst", "Agentic Hedge Fund", "Find quality compounders under 20x earnings", "Should the fund buy Adobe?"]) expect(html).toContain(text);
    await page.goto("/?mock=ok");
    await expect(page.getByRole("heading", { level: 1 })).toHaveText("Your own Analyst");
    await expect(page.getByText("Nebula, Glint's own Agentic Hedge Fund")).toBeVisible();
    // The lead's figure is the build's own: mock mode's meta says 300 companies.
    await expect(page.getByText(/^Nebula screens 300 SEC filers, writes the research and builds the pitch\./)).toBeVisible();
    await expect(page.getByRole("form", { name: "Ask Nebula" }).first()).toBeVisible();
    await expect(page.getByRole("textbox", { name: "Ask Nebula" }).first()).toBeVisible();
    await expect(page.getByRole("list", { name: "Examples" }).first().getByRole("button")).toHaveText(EXAMPLES.map(([t]) => t));
    await expect(page.locator('main [data-backdrop="home-hero"]')).toHaveCount(1);
    await expect(page).toHaveTitle("Glint · Your own Analyst");
  });

  for (const [prompt, where, says] of EXAMPLES) {
    test(`by mouse: "${prompt}" opens the right page, and calls nothing`, async ({ page }) => {
      const writes = watchWrites(page);
      await page.goto("/?mock=ok");
      await page.waitForLoadState("networkidle");
      await page.getByRole("list", { name: "Examples" }).first().getByRole("button", { name: prompt }).click();
      await landed(page, where);
      await page.waitForLoadState("networkidle");
      expect(writes).toEqual([]);
    });

    test(`by keyboard: ⌘K, type "${prompt}", Enter; the line says where before sending`, async ({ page }) => {
      const writes = watchWrites(page);
      await page.goto("/?mock=ok");
      await page.waitForLoadState("networkidle");
      await page.keyboard.press("ControlOrMeta+k");
      const input = page.getByRole("textbox", { name: "Ask Nebula" }).first();
      await expect(input).toBeFocused();
      await page.keyboard.type(prompt);
      await expect(page.locator("#ask-status")).toContainText(says);
      await page.keyboard.press("Enter");
      await landed(page, where);
      await page.waitForLoadState("networkidle");
      expect(writes).toEqual([]);
    });
  }

  test("the room opens with the company and the trade filled in, and starts nothing", async ({ page }) => {
    const writes = watchWrites(page);
    await page.goto("/fund/room?ticker=ADBE&action=sell&mock=ok");
    await expect(page.getByLabel("Ticker")).toHaveValue("ADBE");
    await expect(page.getByRole("form", { name: "Start a debate" })).toContainText("Sell a holding");
    await page.getByLabel("Ticker").fill("SYN0001");
    await expect(page.getByLabel("Ticker")).toHaveValue("SYN0001");
    expect(writes).toEqual([]);
  });

  test("an unroutable prompt stays, says so, points at the examples and calls nothing", async ({ page }) => {
    const writes = watchWrites(page);
    const searched: string[] = [];
    page.on("request", (r) => r.url().includes("/api/search") && searched.push(r.url()));
    await page.goto("/?mock=ok");
    await page.waitForLoadState("networkidle");
    const input = page.getByRole("textbox", { name: "Ask Nebula" }).first();
    await input.fill("hello there");
    await input.press("Enter");
    await expect(page.locator("#ask-status")).toHaveText("That doesn’t read like a screen, a report, a pitch or a trade. Try one of these.");
    await expect(page).toHaveURL(/\/\?mock=ok$/);
    await expect(page.getByRole("list", { name: "Examples" }).first()).toHaveAttribute("data-attention", "true");
    // A name the build doesn't have is said, not guessed.
    await input.fill("Pitch Zorblax long");
    await input.press("Enter");
    await expect(page.locator("#ask-status")).toHaveText("No company called Zorblax in this build. Try a ticker, or one of these.");
    await expect(page).toHaveURL(/\/\?mock=ok$/);
    expect(writes).toEqual([]);
    expect(searched.every((u) => !u.includes("hello"))).toBe(true);
    // No example, chip or line on Home mentions calls while they are hidden (WT-61).
    await expect(page.getByRole("main")).not.toContainText(/\bcalls?\b/i);
  });

  test("⌘K focuses the bar; pressed again in the bar, it opens the palette", async ({ page }) => {
    await page.goto("/?mock=ok");
    await page.waitForLoadState("networkidle");
    const input = page.getByRole("textbox", { name: "Ask Nebula" }).first();
    await page.keyboard.press("ControlOrMeta+k");
    await expect(input).toBeFocused();
    await expect(page.getByRole("dialog")).toHaveCount(0);
    await page.keyboard.press("ControlOrMeta+k");
    await expect(page.getByRole("dialog")).toBeVisible();
    await page.keyboard.press("Escape");
    // Elsewhere ⌘K still opens the palette at once.
    await page.goto("/screener?mock=ok");
    await page.waitForLoadState("networkidle");
    await page.keyboard.press("ControlOrMeta+k");
    await expect(page.getByRole("dialog")).toBeVisible();
  });

  test("Add a filing starts a filing request in the bar", async ({ page }) => {
    await page.goto("/?mock=ok");
    await page.waitForLoadState("networkidle");
    await page.getByRole("button", { name: "Add a filing" }).first().click();
    const input = page.getByRole("textbox", { name: "Ask Nebula" }).first();
    await expect(input).toBeFocused();
    await expect(input).toHaveValue("Read the annual report of ");
    await page.keyboard.type("Adobe");
    await page.keyboard.press("Enter");
    await expect(page).toHaveURL(/\/research\/ADBE\/filing$/, { timeout: 15_000 });
  });
});

/** The scale and the turn of an exhibit's moving frame, from its computed transform. */
const pose = (page: Page, id: string) =>
  page.getByTestId(`exhibit-${id}`).evaluate((el) => {
    const frame = el.firstElementChild as HTMLElement;
    const t = getComputedStyle(frame).transform;
    const m = new DOMMatrixReadOnly(t === "none" ? undefined : t);
    return { scale: Math.hypot(m.m11, m.m12, m.m13), turned: Math.abs(m.m13) + Math.abs(m.m23) > 1e-4, opacity: Number(getComputedStyle(frame).opacity), played: el.getAttribute("data-played") };
  });

test.describe("home exhibits (MOTION.md §7)", () => {
  test("hover: it grows and turns toward the cursor, plays once, the others recede; leaving settles it", async ({ page }) => {
    await page.goto("/?mock=ok");
    await page.waitForLoadState("networkidle");
    const ex = page.getByTestId("exhibit-screen");
    await ex.scrollIntoViewIfNeeded();
    expect((await pose(page, "screen")).played).toBeNull(); // armed, and not played yet
    const box = (await ex.boundingBox())!;
    await page.mouse.move(box.x + box.width * 0.85, box.y + box.height * 0.2, { steps: 4 });
    await expect.poll(async () => (await pose(page, "screen")).scale).toBeGreaterThan(1.03);
    const lifted = await pose(page, "screen");
    expect(lifted.turned).toBe(true);
    expect(lifted.played).toBe("true");
    await expect(ex).toHaveAttribute("data-active", "true");
    for (const other of ["read", "pitch", "debate"]) await expect.poll(async () => (await pose(page, other)).opacity).toBeLessThan(0.72);
    await page.mouse.move(5, box.y + box.height / 2);
    await expect.poll(async () => (await pose(page, "screen")).scale, { timeout: 4000 }).toBeLessThan(1.002);
    expect((await pose(page, "screen")).played).toBe("true"); // the sample holds its end state
    await expect.poll(async () => (await pose(page, "read")).opacity).toBeGreaterThan(0.98);
  });

  test("keyboard focus: it lifts and plays with no turn; the link opens the page", async ({ page }) => {
    await page.goto("/?mock=ok");
    await page.waitForLoadState("networkidle");
    const link = page.getByRole("link", { name: "Open the screener with Quality compounders" });
    // Tab onto it from the link just before, so the browser counts it as keyboard focus.
    await page.getByRole("link", { name: "Open the screener", exact: true }).focus();
    await page.keyboard.press("Tab");
    await expect(link).toBeFocused();
    await expect.poll(async () => (await pose(page, "screen")).scale).toBeGreaterThan(1.03);
    const p = await pose(page, "screen");
    expect(p.turned).toBe(false);
    expect(p.played).toBe("true");
    await page.keyboard.press("Enter");
    await landed(page, PRESET_URL);
  });

  test("touch: no hover state; the sample plays once it is 60% in view", async ({ browser }) => {
    const context = await browser.newContext({ viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true });
    const page = await context.newPage();
    await page.goto("/?mock=ok");
    await page.waitForLoadState("networkidle");
    const ex = page.getByTestId("exhibit-debate");
    expect(await ex.getAttribute("data-played")).toBeNull();
    await ex.scrollIntoViewIfNeeded();
    await expect(ex).toHaveAttribute("data-played", "true");
    expect((await pose(page, "debate")).scale).toBeLessThan(1.002);
    await context.close();
  });

  test("no layout shift from hovering the exhibits or scrolling the page", async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto("/?mock=ok");
    await page.waitForLoadState("networkidle");
    await page.waitForTimeout(1500);
    await page.evaluate(() => {
      const w = window as unknown as { __shifts: string[] };
      w.__shifts = [];
      new PerformanceObserver((list) => {
        for (const e of list.getEntries() as (PerformanceEntry & { value: number; hadRecentInput: boolean; sources?: { node?: Node | null }[] })[])
          if (!e.hadRecentInput && e.value > 0) w.__shifts.push(`${e.value.toFixed(4)} ${(e.sources ?? []).map((s) => (s.node as Element | null)?.outerHTML?.slice(0, 80)).join(" | ")}`);
      }).observe({ type: "layout-shift" });
    });
    for (const id of ["screen", "read", "pitch", "debate"]) {
      const ex = page.getByTestId(`exhibit-${id}`);
      await ex.scrollIntoViewIfNeeded();
      const box = (await ex.boundingBox())!;
      await page.mouse.move(box.x + box.width * 0.3, box.y + box.height * 0.7, { steps: 6 });
      await page.waitForTimeout(900);
      await page.mouse.move(box.x + box.width * 0.9, box.y + box.height * 0.1, { steps: 6 });
      await page.waitForTimeout(300);
      await page.mouse.move(2, 450);
    }
    for (let i = 0; i < 12; i++) {
      await page.mouse.wheel(0, i < 6 ? -900 : 900);
      await page.waitForTimeout(120);
    }
    await page.waitForTimeout(600);
    expect(await page.evaluate(() => (window as unknown as { __shifts: string[] }).__shifts)).toEqual([]);
  });

  test("the three figures are the build's: companies, metrics and the filings date match the API", async ({ page }) => {
    await page.goto("/?mock=ok");
    await page.waitForLoadState("networkidle");
    const meta = await page.evaluate(async () => (await fetch("/api/meta")).json());
    const metrics = await page.evaluate(async () => (await fetch("/api/metrics")).json());
    await page.getByRole("list", { name: "From this build" }).scrollIntoViewIfNeeded();
    const fmt = (n: number) => n.toLocaleString("en-US");
    // The screen-reader copy holds the final figure from the start; the shown copy counts up to it.
    await expect(page.getByTestId("proof-companies").locator(".sr-only")).toHaveText(fmt(meta.universe_counts.companies));
    await expect(page.getByTestId("proof-metrics").locator(".sr-only")).toHaveText(fmt(metrics.metrics.length));
    // And what is on screen reaches it, moving sky or still (a software-drawn sky never runs the act).
    const shown = (id: string) => page.getByTestId(id).locator("span[aria-hidden]:not(.invisible)");
    await expect(shown("proof-companies")).toHaveText(fmt(meta.universe_counts.companies));
    await expect(shown("proof-metrics")).toHaveText(fmt(metrics.metrics.length));
    await expect(page.getByTestId("proof-filings")).toContainText(/\d{4}-\d{2}-\d{2}/);
    await expect(page.getByRole("main").locator('[data-provenance="real"]')).toHaveCount(1);
    // Every exhibit carries its label.
    await expect(page.getByRole("main").locator('[data-exhibit] [data-provenance="illustrative"]')).toHaveCount(4);
  });

  test("phones: no sideways scroll", async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto("/?mock=ok");
    await page.waitForLoadState("networkidle");
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  });

  test.describe("reduced motion", () => {
    test.use({ reducedMotion: "reduce" });
    test("the samples show their end; hover changes the border and nothing moves (screenshot)", async ({ page }, testInfo) => {
      await page.setViewportSize({ width: 1440, height: 900 });
      await page.goto("/?mock=ok");
      await page.waitForLoadState("networkidle");
      const ex = page.getByTestId("exhibit-screen");
      await ex.scrollIntoViewIfNeeded();
      expect(await ex.getAttribute("data-played")).toBe("true");
      // The funnel's bars are full, with no hover.
      const bars = await ex.locator("ol li span.origin-left").evaluateAll((els) => els.map((e) => getComputedStyle(e).scale));
      expect(bars.length).toBe(6);
      expect(bars.every((s) => s === "none" || s === "1")).toBe(true);
      // And every count on screen is its final figure (the copy screen readers get).
      const counts = await ex.locator("ol li").evaluateAll((rows) =>
        rows.map((r) => [r.querySelector(".num span[aria-hidden]:not(.invisible)")?.textContent, r.querySelector(".num .sr-only")?.textContent]),
      );
      expect(counts.length).toBe(6);
      for (const [shown, final] of counts) expect(shown).toBe(final);
      const before = await ex.boundingBox();
      await page.mouse.move(before!.x + before!.width * 0.9, before!.y + before!.height * 0.1);
      await expect(ex).toHaveAttribute("data-active", "true");
      await page.waitForTimeout(500);
      const p = await pose(page, "screen");
      expect(p.scale).toBeCloseTo(1, 5);
      expect(p.turned).toBe(false);
      expect(await ex.boundingBox()).toEqual(before);
      const shot = await page.screenshot();
      await testInfo.attach("home-reduced-motion", { body: shot, contentType: "image/png" });
      expect(shot.byteLength).toBeGreaterThan(10_000);
    });
  });
});
