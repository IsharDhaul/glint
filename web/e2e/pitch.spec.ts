import { expect, test } from "@playwright/test";

// The pitch canvas (docs/design/HANDOFF.md §5, WT-47): a pitch the engine makes from a stored
// research report. Every figure on a slide is one of the report's claims, the size is the limit
// checker's, and no model is called to make or open one.

test("pitches lists both sides and opens the long one", async ({ page }) => {
  await page.goto("/pitches?mock=ok");
  await expect(page.getByRole("heading", { level: 1, name: "Pitches" })).toBeVisible();
  const rows = page.getByRole("list", { name: "Pitches" }).getByRole("listitem");
  await expect(rows).toHaveCount(2);
  await rows.filter({ hasText: "Long SYN0001" }).getByRole("link").click();
  await expect(page).toHaveURL(/\/pitches\/mock-pitch-long/);
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Synthetic Co 0001, long");
  await expect(page.getByRole("note")).toContainText("No narrative. This pitch was made without a model.");
  await expect(page.getByRole("main").locator('[data-provenance="real"]')).toContainText("figures from the report, no narrative");
});

test("the deck opens on the call, and every figure on a slide has a source in the panel", async ({ page }) => {
  await page.goto("/pitches/mock-pitch-long?mock=ok");
  const slide = page.getByRole("region", { name: "Slide", exact: true }).getByRole("article");
  // The cover: the recommendation, the price and the size, as on an analyst's first slide.
  await expect(slide.getByRole("heading")).toHaveText("Long SYN0001");
  await expect(slide).toContainText("Stock pitch");
  // Display sizes are cqw; a slide is its own container, so its title scales with the slide, not
  // the window, and fits inside it at any width.
  const [title, height] = await slide.evaluate((el) => [parseFloat(getComputedStyle(el.querySelector("h2")!).fontSize), el.getBoundingClientRect().height]);
  expect(title).toBeLessThanOrEqual(72);
  expect(title).toBeLessThan(height / 5);
  const call = slide.getByRole("list", { name: "The call in figures" }).getByRole("listitem");
  await expect(call).toHaveCount(4);
  await expect(call.last()).toContainText("15.0%");
  await expect(call.last()).toContainText("Largest size the mandate allows");

  // Thesis: tiles beside revenue by fiscal year. The slide is paper, whatever the page's theme.
  await page.keyboard.press("ArrowRight");
  await expect(slide.getByRole("heading")).toHaveText("Thesis: growth, margins and returns");
  await expect(slide).toHaveAttribute("data-theme", "paper"); // Dune's paper row, as in the deck
  const figures = slide.getByRole("list", { name: "Thesis: figures" }).getByRole("listitem");
  await expect(figures).toHaveCount(6);
  const bars = slide.getByRole("list", { name: "Revenue by fiscal year" }).getByRole("listitem");
  await expect(bars).toHaveCount(5);
  const sources = page.getByRole("list", { name: "Numbers on this slide, each with its source" }).getByRole("listitem");
  await expect(sources).toHaveCount(11);
  await expect(sources.first()).toContainText("Glint metric");
  // The value on the slide is the value in the panel, tile and bar alike.
  await expect(sources.first()).toContainText((await figures.first().locator("p").first().textContent())!);
  await expect(sources.last()).toContainText((await bars.last().locator("span").first().textContent())!);
  await expect(slide).not.toContainText(/investment advice|Paper money only/);

  await page.keyboard.press("ArrowLeft");
  await expect(slide.getByRole("heading")).toHaveText("Long SYN0001");
});

test("the strip walks the deck: peers table, valuation, risks, sizing; unwritten sections have no slide", async ({ page }) => {
  await page.goto("/pitches/mock-pitch-long?mock=ok");
  const slide = page.getByRole("region", { name: "Slide", exact: true }).getByRole("article");
  const strip = page.getByRole("navigation", { name: "Slides" });
  await expect(strip.getByRole("button")).toHaveCount(6);
  await expect(page.getByRole("note")).toContainText("Not written yet, so without a slide: Catalysts, What would change our mind.");

  await strip.getByRole("button", { name: /Variant view/ }).click();
  const table = slide.getByRole("table", { name: "SYN0001 against its peers" });
  await expect(table.getByRole("columnheader")).toHaveText(["Measure", "SYN0001", "Peer median", "Percentile among peers"]);
  await expect(table.getByRole("row")).toHaveCount(5);

  await strip.getByRole("button", { name: /Valuation/ }).click();
  const dcf = slide.getByRole("list", { name: "Discounted cash flow" });
  await expect(dcf.getByRole("listitem").first()).toContainText("(a choice)");
  await expect(page.getByRole("complementary", { name: "Sources and sizing" })).toContainText("A choice, not a fact");

  await strip.getByRole("button", { name: /Risks/ }).click();
  await expect(slide.getByRole("list", { name: "Flags" })).toContainText("Thin coverage");

  await strip.getByRole("button", { name: /Sizing/ }).click();
  await expect(strip.getByRole("button", { name: /Sizing/ })).toHaveAttribute("aria-current", "true");
  await expect(slide).toContainText("15.0%");
  await expect(slide).toContainText("of the fund is the largest size every limit allows.");
});

test("a slide wears the deck's four colours: sand ground, dark ink, a bronze kicker, a copper mark and latest bar", async ({ page }) => {
  await page.goto("/pitches/mock-pitch-long?mock=ok");
  await page.getByRole("navigation", { name: "Slides" }).getByRole("button", { name: /Thesis/ }).click();
  const slide = page.getByRole("region", { name: "Slide", exact: true }).getByRole("article");
  await expect(slide).toHaveAttribute("data-slide", "thesis");
  await expect(page.locator("[data-slide-place]")).toHaveText("Slide 2 of 6, Thesis");
  // Colours as the browser paints them, in sRGB, whatever notation the tokens use.
  const painted = await slide.evaluate((el) => {
    const rgb = (colour: string) => {
      const canvas = document.createElement("canvas");
      canvas.width = canvas.height = 1;
      const g = canvas.getContext("2d")!;
      g.fillStyle = colour;
      g.fillRect(0, 0, 1, 1);
      return [...g.getImageData(0, 0, 1, 1).data].slice(0, 3);
    };
    const bars = [...el.querySelectorAll('[aria-label="Revenue by fiscal year"] rect')];
    return {
      ground: rgb(getComputedStyle(el).backgroundColor),
      ink: rgb(getComputedStyle(el.querySelector("h2")!).color),
      kicker: rgb(getComputedStyle(el.querySelector("[data-kicker]")!).color),
      mark: rgb(getComputedStyle(el.querySelector("[data-title-mark]")!).backgroundColor),
      bar: rgb(getComputedStyle(bars[0]!).fill),
      latestBar: rgb(getComputedStyle(bars.at(-1)!).fill),
    };
  });
  // engine/glint/pitch/deck.py: PAPER #EDE3CF, INK #1C1611, BRONZE #7A4E2A, COPPER #C98A52 (±1 for rounding).
  const near = (got: number[], want: number[]) => got.forEach((v, i) => expect(Math.abs(v - want[i]!)).toBeLessThanOrEqual(1));
  near(painted.ground, [0xed, 0xe3, 0xcf]);
  near(painted.ink, [0x1c, 0x16, 0x11]);
  near(painted.kicker, [0x7a, 0x4e, 0x2a]);
  near(painted.mark, [0xc9, 0x8a, 0x52]);
  near(painted.bar, [0x7a, 0x4e, 0x2a]);
  near(painted.latestBar, [0xc9, 0x8a, 0x52]);
});

test("Short switches to the other side, which the fund can't act on", async ({ page }) => {
  await page.goto("/pitches/mock-pitch-long?mock=ok");
  await page.getByRole("radiogroup", { name: "Side of the pitch" }).getByRole("radio", { name: "Short" }).click();
  await expect(page).toHaveURL(/\/pitches\/mock-pitch-short/);
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Synthetic Co 0001, short");
  await expect(page.getByRole("complementary", { name: "Sources and sizing" })).toContainText("The fund can't act on this pitch: mandate version 1 allows no shorts.");
});

test("the research report makes a pitch", async ({ page }) => {
  await page.goto("/research/SYN0001?mock=ok");
  await expect(page.getByRole("note").filter({ hasText: "Plain view." })).toBeVisible();
  await page.getByRole("navigation", { name: "Next steps" }).getByRole("button", { name: "Pitch it short" }).click();
  await expect(page).toHaveURL(/\/pitches\/mock-pitch-short/);
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Synthetic Co 0001, short");
});

test("an unknown pitch says so", async ({ page }) => {
  await page.goto("/pitches/nope?mock=ok");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("No such pitch");
  await expect(page.getByRole("main").getByRole("link", { name: "See every pitch" })).toHaveAttribute("href", "/pitches");
});

test("Print gives the whole deck, one slide to a 16:9 page, and nothing else", async ({ page }) => {
  await page.goto("/pitches/mock-pitch-long?mock=ok");
  await expect(page.getByRole("button", { name: "Print" })).toBeVisible();
  const deck = page.locator(".pitch-print");
  await expect(deck).toBeHidden(); // on screen the print copy isn't rendered
  await page.emulateMedia({ media: "print" });
  await expect(deck).toBeVisible();
  await expect(deck.locator("[data-slide]")).toHaveCount(6);
  await expect(page.getByRole("banner")).toBeHidden();
  await expect(page.getByRole("navigation", { name: "Slides" })).toBeHidden();
  // Synthetic data is labelled on every printed slide (the page's banner doesn't print).
  await expect(deck.getByText("Synthetic data: not a real company")).toHaveCount(6);
  const pdf = await page.pdf({ preferCSSPageSize: true, printBackground: true });
  expect((pdf.toString("latin1").match(/\/Type\s*\/Page\b/g) ?? []).length).toBe(6);
});
