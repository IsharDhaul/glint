import AxeBuilder from "@axe-core/playwright";
import { expect, type Page, test } from "@playwright/test";
import { readFileSync } from "node:fs";
import path from "node:path";
import { formatFrac, formatUsd } from "../src/lib/format";

// The fundamentals panes under the price chart (WT-53 step 3): revenue, operating margin, ROIC and
// P/E on the same crosshair as the price against SPY, each value at its period end with its
// source, and "—" with its reason where the build has none. The figures are compared with the
// engine's own history file (web/mocks/history.json).

const history = JSON.parse(readFileSync(path.join(process.cwd(), "mocks", "history.json"), "utf8")) as { periods: { ttm: string[] }; series: Record<string, Record<string, { ttm: number[] }>> };
const CIK = "9000000001"; // SYN0001
const ttm = (metric: string) => history.series[CIK]![metric]!.ttm;
const ends = history.periods.ttm;

const readout = (page: Page) => page.getByTestId("pane-readout");
const chart = (page: Page) => page.locator("[data-price-panes]");

test("one chart carries the price and four panes, and the latest figures are read at their period ends", async ({ page }) => {
  await page.goto("/screener/SYN0001?mock=ok");
  await expect(chart(page)).toHaveAttribute("data-ready", "true");
  await expect(chart(page)).toHaveAttribute("data-panes", "5"); // price + revenue, margin, ROIC, P/E: one crosshair
  await expect(readout(page)).toContainText("Latest fundamentals");
  const last = ends.at(-1)!;
  const rev = readout(page).locator('[data-pane="revenue_ttm"]');
  await expect(rev.getByTestId("pane-revenue_ttm")).toHaveText(formatUsd(ttm("revenue_ttm").at(-1)!));
  await expect(rev).toContainText(`trailing twelve months to ${last}`);
  await expect(rev.getByRole("link", { name: /Glint metric revenue_ttm/ })).toHaveAttribute("href", "/metrics#revenue_ttm");
  await expect(readout(page).getByTestId("pane-operating_margin")).toHaveText(formatFrac(ttm("operating_margin").at(-1)!));
});

test("a pane the build has no history for shows a dash and the reason, not an empty chart", async ({ page }) => {
  await page.goto("/screener/SYN0001?mock=ok");
  for (const [metric, name] of [["roic", "ROIC"], ["pe_ttm", "P/E (TTM)"]] as const) {
    const cell = readout(page).locator(`[data-pane="${metric}"]`);
    await expect(cell.getByTestId(`pane-${metric}`)).toHaveText("—");
    await expect(cell).toContainText(`This build keeps no history of ${name} for this company.`);
  }
});

test("keyboard: the arrow keys step through period ends and the readout follows, never ahead of a period", async ({ page }) => {
  await page.goto("/screener/SYN0001?mock=ok");
  await expect(chart(page)).toHaveAttribute("data-ready", "true");
  const group = page.getByRole("group", { name: /Left and right arrow keys step through period ends/ });
  await group.focus();
  await page.keyboard.press("End");
  const inWindow = ends.filter((d) => d >= "2025-01-14" && d <= "2026-01-01"); // the mock's bars
  const newest = inWindow.at(-1)!;
  await expect(readout(page)).toContainText(`Fundamentals as of ${newest}`);
  await expect(readout(page).getByTestId("pane-operating_margin")).toHaveText(formatFrac(ttm("operating_margin").at(-1)!));
  await page.keyboard.press("ArrowLeft");
  const prev = inWindow.at(-2)!;
  await expect(readout(page)).toContainText(`Fundamentals as of ${prev}`);
  await expect(readout(page).getByTestId("pane-operating_margin")).toHaveText(formatFrac(ttm("operating_margin").at(-2)!));
  await expect(readout(page).locator('[data-pane="operating_margin"]')).toContainText(`to ${prev}`);
  await page.keyboard.press("Home");
  await expect(readout(page)).toContainText(`Fundamentals as of ${inWindow[0]!}`);
  await page.keyboard.press("Escape");
  await expect(readout(page)).toContainText("Latest fundamentals");
  // The step is announced for a screen reader, in words.
  await page.keyboard.press("End");
  await expect(page.getByRole("status").filter({ hasText: `${newest}:` })).toContainText("Operating margin");
});

test("from the latest, Left shows the period before the newest and Right selects the newest", async ({ page }) => {
  await page.goto("/screener/SYN0001?mock=ok");
  await expect(chart(page)).toHaveAttribute("data-ready", "true");
  const inWindow = ends.filter((d) => d >= "2025-01-14" && d <= "2026-01-01");
  const group = page.getByRole("group", { name: /Left and right arrow keys step through period ends/ });
  await group.focus();
  await page.keyboard.press("ArrowLeft"); // the first press must show something new
  await expect(readout(page)).toContainText(`Fundamentals as of ${inWindow.at(-2)!}`);
  await page.keyboard.press("Escape");
  await expect(readout(page)).toContainText("Latest fundamentals");
  await page.keyboard.press("ArrowRight");
  await expect(readout(page)).toContainText(`Fundamentals as of ${inWindow.at(-1)!}`);
});

test("a pointer on the chart moves the readout, and leaving it returns to the latest", async ({ page }) => {
  await page.goto("/screener/SYN0001?mock=ok");
  await expect(chart(page)).toHaveAttribute("data-ready", "true");
  await chart(page).scrollIntoViewIfNeeded();
  const box = (await chart(page).boundingBox())!;
  await page.mouse.move(box.x + box.width * 0.5, box.y + 60);
  await page.mouse.move(box.x + box.width * 0.52, box.y + 62);
  await expect(readout(page)).toContainText("Fundamentals as of 20");
  await page.mouse.move(box.x + box.width * 0.5, 5); // off the chart, above it
  await expect(readout(page)).toContainText("Latest fundamentals");
});

test("the same figures are in a table, one row per period end", async ({ page }) => {
  await page.goto("/screener/SYN0001?mock=ok");
  await page.getByText("The same figures as a table").click();
  const table = page.getByRole("table", { name: /Revenue, operating margin, ROIC and P\/E at each period end/ });
  await expect(table.getByRole("row")).toHaveCount(1 + ends.length);
  await expect(table.getByRole("row").nth(1)).toContainText(ends.at(-1)!);
  await expect(table.getByRole("row").nth(1)).toContainText(formatFrac(ttm("operating_margin").at(-1)!));
  await expect(table.getByRole("row").nth(1).getByText("—").first()).toBeVisible(); // ROIC: no history
});

for (const [theme, width] of [["night", 1440], ["night", 390], ["assay", 1440]] as const) {
  test(`axe is clean on the price section at ${String(width)} wide (${theme})`, async ({ page }) => {
    test.setTimeout(90_000);
    await page.addInitScript((t) => localStorage.setItem("glint.theme", t), theme);
    await page.setViewportSize({ width, height: 900 });
    await page.goto("/screener/SYN0001?mock=ok");
    await expect(chart(page)).toHaveAttribute("data-ready", "true");
    await page.getByText("The same figures as a table").click();
    const res = await new AxeBuilder({ page }).include('[aria-label="Price"]').withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
    const bad = res.violations.filter((v) => v.impact === "serious" || v.impact === "critical");
    expect(bad.map((v) => `${v.id}: ${v.help}\n${v.nodes.slice(0, 3).map((n) => n.target.join(" ")).join("\n")}`)).toEqual([]);
  });
}
