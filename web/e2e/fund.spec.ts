import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";

// The fund page (docs/design/HANDOFF.md, WT-48): value against SPY, positions, the mandate's
// limits as gauges, and the append-only ledger.

test.beforeEach(async ({ page }) => {
  await page.goto("/fund?mock=ok");
});

test("the header names the fund with no disclaimer; the four figures carry their context", async ({ page }) => {
  await expect(page.getByRole("heading", { level: 1, name: "Your fund" })).toBeVisible();
  await expect(page.getByRole("main")).not.toContainText(/Paper money only|investment advice/);
  await expect(page.getByRole("region", { name: "Fund value" })).toContainText("$1.09M");
  await expect(page.getByRole("region", { name: "Fund value" })).toContainText("At the close of 2026-01-01.");
  const ret = page.getByRole("region", { name: "Return since the start" });
  await expect(ret).toContainText("9.0%");
  await expect(ret).toContainText("SPY over the same sessions: 17.0%");
  await expect(ret).toContainText("Behind SPY by 8.0 pp. Price only, no dividends.");
  await expect(page.getByRole("region", { name: "Drawdown" })).toContainText("−5.4%");
  await expect(page.getByRole("region", { name: "Drawdown" })).toContainText("The brake stops new buys at −15.0%.");
  await expect(page.getByRole("region", { name: "Cash", exact: true })).toContainText("42.1% of the fund.");
});

test("cash's share and the risk figures are the API's, each with its definition", async ({ page }) => {
  // FundSummary.cash_weight, volatility, beta, max_drawdown and returns_used (WT-55): nothing here is worked out in the browser.
  await expect(page.getByRole("region", { name: "Cash", exact: true })).toContainText("42.1% of the fund.");
  const risk = page.getByRole("region", { name: "Risk", exact: true });
  await expect(risk).toContainText("From 119 daily returns of the fund's value. Price only.");
  await expect(risk.locator('[data-risk="Volatility"]')).toContainText("18.5%");
  await expect(risk.locator('[data-risk="Volatility"]')).toContainText("scaled to a year (× √252)");
  await expect(risk.locator('[data-risk="Beta against SPY"]')).toContainText("0.01");
  await expect(risk.locator('[data-risk="Beta against SPY"]')).toContainText("÷ the variance of SPY's");
  await expect(risk.locator('[data-risk="Worst drawdown"]')).toContainText("−6.0%");
});

test("value against SPY is drawn from the fund's own sessions", async ({ page }) => {
  const chart = page.getByRole("region", { name: "Value against SPY" });
  await expect(chart.locator("[data-price-chart]")).toHaveAttribute("data-ready", "true");
});

test("positions link to their companies; the mandate's limits are gauges in words", async ({ page }) => {
  const positions = page.getByRole("list", { name: "Positions" });
  await expect(positions.getByRole("listitem")).toHaveCount(5);
  await expect(positions.getByRole("listitem").first().getByRole("link")).toHaveAttribute("href", /\/screener\/SYN(?:\d{4}|[QW])/);
  const limits = page.getByRole("list", { name: "Limits" });
  await expect(limits.locator('[data-gauge="single_name"]')).toContainText(/Largest position: SYN(?:\d{4}|[QW])/);
  await expect(limits.locator('[data-gauge="cash"]')).toContainText("42.1%, floor 5.0%");
  await expect(limits.locator('[data-gauge="drawdown"]')).toContainText("−5.4%, brake at −15.0%");
  // In the sample fund two holdings have grown past their limits since they were bought: said in words, not only colour.
  await expect(limits.locator('[data-gauge="single_name"]')).toContainText("Above the limit: 20.5% of a 15.0% limit");
  await expect(limits.locator('[data-gauge="sector"]')).toContainText("Largest sector: Health Care");
  await expect(limits.locator('[data-breached="true"]')).toHaveCount(2);
  await expect(page.getByRole("region", { name: "Mandate" })).toContainText("a holding that has grown since it was bought can sit above a limit here");
  await expect(page.getByRole("region", { name: "Mandate" })).toContainText("Limits are enforced in code.");
});

test("the ledger is newest first, says the chain verifies, and can show everything", async ({ page }) => {
  const ledger = page.getByRole("region", { name: "Ledger" });
  await expect(ledger.getByRole("status")).toContainText("18 of 18 records, newest first. The hash chain verifies: no record has been changed.");
  const rows = ledger.getByRole("table").locator("tbody tr");
  await expect(rows).toHaveCount(18);
  await expect(rows.last()).toContainText("Started with $1.00M, paper money only.");
  await expect(ledger.getByRole("table")).toContainText("Bought 3,532 SYN0001 at $33.25 (close $33.23, 5.0 bps slippage).");
  await ledger.getByRole("radio", { name: "Everything" }).click();
  await expect(ledger.getByRole("status")).toContainText("25 of 138 records");
  await ledger.getByRole("button", { name: "Show 50 more" }).click();
  await expect(rows).toHaveCount(75);
});

test("a trade's record opens to show its trail; the mock's orders were placed without a decision", async ({ page }) => {
  const ledger = page.getByRole("region", { name: "Ledger" });
  // The fund's starting record isn't part of a trade, so it doesn't open.
  await expect(ledger.locator("tbody tr").last().getByRole("button")).toHaveCount(0);
  // The oldest fill: SYN0001 bought at inception. Its label turns to "hide" once open, so hold it by number.
  const label = await ledger.getByRole("button", { name: /^Fill \d+: show the trade's trail$/ }).last().getAttribute("aria-label");
  const fill = ledger.getByRole("button", { name: new RegExp(`^${label!.split(":")[0]}:`) });
  await fill.focus();
  await page.keyboard.press("Enter");
  await expect(fill).toHaveAttribute("aria-expanded", "true");
  const trail = ledger.getByRole("region", { name: "Trail of the SYN0001 trade" });
  await expect(trail).toContainText("Placed without a decision: no proposal, limit check or debate is linked to this order");
  await expect(trail).toContainText("Buy 3,532 SYN0001, to fill at the close of");
  await expect(trail).toContainText("Bought 3,532 SYN0001 at $33.25 (close $33.23, 5.0 bps slippage).");
  await expect(trail.getByRole("link", { name: /Read what each agent said/ })).toHaveCount(0);
  // Axe, open, at 1440 and 390 wide: serious and critical violations fail (as in a11y.spec.ts).
  for (const width of [1440, 390]) {
    await page.setViewportSize({ width, height: 900 });
    const res = await new AxeBuilder({ page }).include("#ledger-trail-" + label!.match(/\d+/)![0]).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
    expect(res.violations.filter((v) => v.impact === "serious" || v.impact === "critical").map((v) => v.id), `${width} wide`).toEqual([]);
  }
  await page.setViewportSize({ width: 1280, height: 720 });
  await fill.focus();
  await page.keyboard.press("Enter");
  await expect(trail).toHaveCount(0);
});

test("phones: no sideways scroll", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/fund?mock=ok");
  await expect(page.getByRole("list", { name: "Positions" })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
});

// The chart draws its time axis on a canvas: a date label centred on the last session used to run
// past the plot's right edge, where the price scale cut it ("20:"). The axis canvas is the plot's
// width, so the rightmost ink on it must stop short of its right edge (WT-62 follow-up).
for (const width of [1440, 390]) {
  test(`the last date label stays inside the plot at ${width} wide`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 });
    await page.goto("/fund?mock=ok");
    const chart = page.getByRole("region", { name: "Value against SPY" }).locator("[data-price-chart]");
    await expect(chart).toHaveAttribute("data-ready", "true");
    await chart.scrollIntoViewIfNeeded();
    await expect(async () => {
      const axis = await chart.evaluate((root) => {
        const rows = root.querySelectorAll("table tr");
        const cells = [...rows[rows.length - 1]!.querySelectorAll("td")];
        const cell = cells.reduce((a, b) => (b.getBoundingClientRect().width > a.getBoundingClientRect().width ? b : a));
        let ink = -1;
        let canvasWidth = 0;
        for (const canvas of cell.querySelectorAll("canvas")) {
          const { width: w, height: h } = canvas;
          canvasWidth = w;
          const data = canvas.getContext("2d")!.getImageData(0, 0, w, h).data;
          for (let x = w - 1; x > ink; x--) {
            let lit = false;
            for (let y = 0; y < h && !lit; y++) lit = data[(y * w + x) * 4 + 3]! > 0;
            if (lit) {
              ink = x;
              break;
            }
          }
        }
        return { ink, canvasWidth, ratio: window.devicePixelRatio };
      });
      expect(axis.ink, "the time axis has labels").toBeGreaterThan(0);
      // At least 2 CSS pixels clear of the edge: a cut label's glyphs reach it.
      expect((axis.canvasWidth - 1 - axis.ink) / axis.ratio).toBeGreaterThanOrEqual(2);
    }).toPass({ timeout: 5000 });
  });
}
