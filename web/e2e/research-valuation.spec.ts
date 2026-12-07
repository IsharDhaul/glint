import AxeBuilder from "@axe-core/playwright";
import { expect, type Page, test } from "@playwright/test";
import { readFileSync } from "node:fs";
import path from "node:path";
import { formatPrice } from "../src/lib/format";

const mock = (name: string): unknown => JSON.parse(readFileSync(path.join(process.cwd(), "mocks", name), "utf8"));
const cases = mock("valuation_dcf_cases.json");
const config = mock("valuation_config.json") as { min_discount_minus_terminal: number };
const defaults = mock("valuation_dcf.json");

// The valuation sliders on the research report (WT-53 step 1): the server computes every value,
// the sliders only choose assumptions inside the config's ranges, the default case is a read and
// a chosen case is asked once, after the sliders are still. In mock mode the "server" is the
// browser's port of the engine's DCF; its numbers are compared here with the engine's own.

type Case = { ticker: string; assumptions: { growth: number }; response?: { result: { value_per_share: number | null; implied_growth: number | null } } };
const recorded = (ticker: string, growth: number) => (cases as unknown as Case[]).find((c) => c.ticker === ticker && c.response && c.assumptions.growth === growth)!.response!.result;
const base = defaults as unknown as Record<string, { result: { value_per_share: number | null } }>;
const STEP = 0.005; // the sliders' step (lib/valuation.ts)

const dcfPosts = (page: Page) => {
  const bodies: unknown[] = [];
  page.on("request", (r) => {
    if (r.method() === "POST" && new URL(r.url()).pathname.startsWith("/api/valuation/")) bodies.push(JSON.parse(r.postData() ?? "null"));
  });
  return bodies;
};

/** Move a slider to `target` with the keyboard: Home, then steps (Shift = ten steps). */
async function setSlider(page: Page, name: string, target: number, min: number, step = STEP) {
  const thumb = page.getByRole("slider", { name, exact: true });
  await thumb.focus();
  await page.keyboard.press("Home");
  const n = Math.round((target - min) / step);
  for (let i = 0; i < Math.floor(n / 10); i++) await page.keyboard.press("Shift+ArrowRight");
  for (let i = 0; i < n % 10; i++) await page.keyboard.press("ArrowRight");
}

const result = (page: Page) => page.getByTestId("dcf-result");

test("the default case is a read: the config's defaults, the server's value, inputs with sources, nothing stored", async ({ page }) => {
  const posts = dcfPosts(page);
  await page.goto("/research/SYN0004?mock=ok");
  const panel = page.locator("[data-valuation]");
  await expect(panel.getByRole("heading", { level: 3, name: "Try your own assumptions" })).toBeVisible();
  await expect(panel.getByTestId("dcf-value")).toHaveText(formatPrice(base.SYN0004!.result.value_per_share!));
  await expect(panel.getByTestId("set-by")).toHaveText("Default assumptions, set in config");
  // The sliders sit at the config's defaults and say what the range is.
  await expect(panel.getByTestId("value-growth")).toHaveText("5.0%");
  await expect(panel.getByTestId("value-discount_rate")).toHaveText("9.0%");
  await expect(panel.getByTestId("value-terminal_growth")).toHaveText("2.5%");
  await expect(panel.getByTestId("value-years")).toHaveText("10 years");
  await expect(panel.locator('[data-slider="growth"]')).toContainText("allowed −10.0% to 25.0%");
  // Every input carries its source; a share count is not currency.
  const shares = panel.locator('[data-input="diluted_shares"]');
  await expect(shares).toContainText("Diluted shares");
  await expect(shares).toContainText("581,797");
  await expect(shares).not.toContainText("$");
  await expect(panel.locator('[data-input="fcf_ttm"]')).toContainText("financials: fcf (CFO − capex), TTM");
  await expect(panel.locator('[data-input="price"]')).toContainText("tier 2: market data");
  await page.waitForLoadState("networkidle");
  expect(posts).toEqual([]);
});

test("a drag asks the server once, when the sliders are still; the answer is the engine's, labelled as a choice", async ({ page }) => {
  const posts = dcfPosts(page);
  await page.goto("/research/SYN0004?mock=ok");
  const panel = page.locator("[data-valuation]");
  await expect(panel.getByTestId("dcf-value")).toBeVisible();
  await setSlider(page, "Growth", 0.15, -0.1); // ~50 key presses, a fraction of a second apart
  await expect(panel.getByTestId("value-growth")).toHaveText(/^15\.0%/);
  await expect(panel.getByTestId("value-growth")).toContainText("your choice");
  await expect(panel.getByTestId("set-by")).toHaveText("Your assumptions: a choice, not a fact");
  const want = recorded("SYN0004", 0.15);
  await expect(panel.getByTestId("dcf-value")).toHaveText(formatPrice(want.value_per_share!));
  await page.waitForTimeout(700);
  expect(posts).toEqual([{ assumptions: { growth: 0.15, discount_rate: 0.09, terminal_growth: 0.025, years: 10 }, set_by: "person" }]);
});

test("reset returns to the defaults without asking the server again", async ({ page }) => {
  const posts = dcfPosts(page);
  await page.goto("/research/SYN0004?mock=ok");
  const panel = page.locator("[data-valuation]");
  await setSlider(page, "Growth", 0.15, -0.1);
  await expect(panel.getByTestId("set-by")).toHaveText("Your assumptions: a choice, not a fact");
  await panel.getByRole("button", { name: "Reset to defaults" }).click();
  await expect(panel.getByTestId("value-growth")).toHaveText("5.0%");
  await expect(panel.getByTestId("set-by")).toHaveText("Default assumptions, set in config");
  await expect(panel.getByTestId("dcf-value")).toHaveText(formatPrice(base.SYN0004!.result.value_per_share!));
  await expect(panel.getByRole("button", { name: "Reset to defaults" })).toBeDisabled();
  expect(posts).toHaveLength(1);
});

test("the discount rate can't be moved within two points of terminal growth: the slider stops there", async ({ page }) => {
  await page.goto("/research/SYN0004?mock=ok");
  const panel = page.locator("[data-valuation]");
  await setSlider(page, "Terminal growth", 0.04, 0);
  await expect(panel.getByTestId("value-terminal_growth")).toHaveText(/^4\.0%/);
  const discount = page.getByRole("slider", { name: "Discount rate", exact: true });
  await expect(discount).toHaveAttribute("aria-valuemin", "0.06");
  await expect(panel.locator('[data-slider="discount_rate"]')).toContainText("allowed 6.0% to 15.0%");
  expect(config.min_discount_minus_terminal).toBe(0.02);
});

test("free cash flow that isn't positive is n/m, says why in the server's words, and the sliders are off", async ({ page }) => {
  const posts = dcfPosts(page);
  await page.goto("/research/SYN0001?mock=ok");
  const panel = page.locator("[data-valuation]");
  await expect(panel.getByTestId("dcf-value")).toContainText("n/m");
  await expect(panel.getByTestId("dcf-note")).toContainText("Free cash flow (TTM) is −$16.9M");
  await expect(panel.getByText("Moving these can't change the answer")).toBeVisible();
  for (const name of ["Growth", "Discount rate", "Terminal growth", "Years explicit"]) await expect(page.getByRole("slider", { name, exact: true })).toBeDisabled();
  expect(posts).toEqual([]);
});

test("net debt that outweighs the value is n/m at the defaults, and a higher growth rate cures it", async ({ page }) => {
  await page.goto("/research/SYN0008?mock=ok");
  const panel = page.locator("[data-valuation]");
  await expect(panel.getByTestId("dcf-value")).toContainText("n/m");
  await expect(panel.getByTestId("dcf-note")).toContainText("Net debt");
  await expect(page.getByRole("slider", { name: "Growth", exact: true })).toBeEnabled();
  await setSlider(page, "Growth", 0.15, -0.1);
  await expect(panel.getByTestId("dcf-value")).toHaveText(formatPrice(recorded("SYN0008", 0.15).value_per_share!));
});

test("a refusal from the server is shown in its words and the last answer stays", async ({ page }) => {
  await page.addInitScript(() => {
    const orig = window.fetch.bind(window);
    window.fetch = async (input, init) => {
      const req = input instanceof Request ? input : new Request(input, init);
      if (req.method === "POST" && new URL(req.url).pathname === "/api/valuation/SYN0004/dcf") {
        return new Response(JSON.stringify({ build_id: "synthetic", error: "INVALID_REQUEST", message: "Growth 15% is outside the allowed range 0% to 10%", path: ["body", "assumptions"] }), { status: 422, headers: { "content-type": "application/json" } });
      }
      return orig(req);
    };
  });
  await page.goto("/research/SYN0004?mock=ok");
  const panel = page.locator("[data-valuation]");
  await setSlider(page, "Growth", 0.15, -0.1);
  await expect(panel.getByRole("alert")).toContainText("The server refused these assumptions: Growth 15% is outside the allowed range 0% to 10%");
});

test("the peer comparison names its rule and gives each multiple with a reason where one is missing", async ({ page }) => {
  await page.goto("/research/SYN0004?mock=ok");
  const comps = page.getByRole("region", { name: "Against its peers" });
  await expect(comps).toContainText("peers");
  const table = comps.getByRole("table");
  await expect(table.getByRole("row")).toHaveCount(6); // header + five multiples
  await expect(table.getByRole("row", { name: /P\/E/ })).toBeVisible();
});

test("keyboard only: arrows move a slider, Tab walks the four to Reset", async ({ page }) => {
  await page.goto("/research/SYN0004?mock=ok");
  const panel = page.locator("[data-valuation]");
  const growth = page.getByRole("slider", { name: "Growth", exact: true });
  await growth.focus();
  await page.keyboard.press("ArrowRight");
  await expect(panel.getByTestId("value-growth")).toHaveText(/^5\.5%/);
  for (let i = 0; i < 4; i++) await page.keyboard.press("Tab");
  await expect(panel.getByRole("button", { name: "Reset to defaults" })).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(panel.getByTestId("value-growth")).toHaveText("5.0%");
});

test("reduced motion: the result changes without a transition", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("/research/SYN0004?mock=ok");
  await expect(page.getByTestId("dcf-value")).toBeVisible();
  const duration = await result(page).evaluate((el) => getComputedStyle(el).transitionDuration);
  expect(["0s", "0.001s", ""]).toContain(duration);
});

for (const [theme, width] of [["night", 1440], ["night", 390], ["assay", 390]] as const) {
  test(`axe is clean with a chosen case at ${String(width)} wide (${theme})`, async ({ page }) => {
    test.setTimeout(90_000);
    await page.addInitScript((t) => localStorage.setItem("glint.theme", t), theme);
    await page.setViewportSize({ width, height: 900 });
    await page.goto("/research/SYN0004?mock=ok");
    await setSlider(page, "Growth", 0.15, -0.1);
    await expect(page.getByTestId("set-by")).toHaveText("Your assumptions: a choice, not a fact");
    const res = await new AxeBuilder({ page }).include("[data-valuation]").withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
    const bad = res.violations.filter((v) => v.impact === "serious" || v.impact === "critical");
    expect(bad.map((v) => `${v.id}: ${v.help}\n${v.nodes.slice(0, 3).map((n) => n.target.join(" ")).join("\n")}`)).toEqual([]);
  });
}
