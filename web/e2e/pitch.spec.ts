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
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Long SYN0001");
  await expect(page.getByRole("note")).toContainText("No narrative. This pitch was made without a model.");
  await expect(page.getByRole("main").locator('[data-provenance="real"]')).toContainText("figures from the report, no narrative");
});

test("a slide's figures each have a source in the panel, and the strip and arrow keys move", async ({ page }) => {
  await page.goto("/pitches/mock-pitch-long?mock=ok");
  const slide = page.getByRole("region", { name: "Slide" }).getByRole("article");
  await expect(slide.getByRole("heading")).toHaveText("Thesis");
  await expect(slide).toContainText("Long SYN0001, slide 1 of 7");
  const figures = slide.getByRole("list", { name: "Thesis: figures" }).getByRole("listitem");
  await expect(figures).toHaveCount(6);
  const sources = page.getByRole("list", { name: "Sources on this slide" }).getByRole("listitem");
  await expect(sources).toHaveCount(6);
  await expect(sources.first()).toContainText("Glint metric");
  // The value on the slide is the value in the panel.
  const value = (await figures.first().locator("p").nth(1).textContent())!;
  await expect(sources.first()).toContainText(value);
  await expect(page.getByRole("complementary", { name: "Sources and sizing" })).toContainText("more figure");

  await page.keyboard.press("ArrowRight");
  await expect(slide.getByRole("heading")).toHaveText("Variant view");
  await page.keyboard.press("ArrowLeft");
  await expect(slide.getByRole("heading")).toHaveText("Thesis");

  const strip = page.getByRole("navigation", { name: "Slides" });
  await expect(strip.getByRole("button")).toHaveCount(7);
  await strip.getByRole("button", { name: /Catalysts/ }).click();
  await expect(slide).toContainText("Nothing on this slide yet.");
  await strip.getByRole("button", { name: /Sizing/ }).click();
  await expect(strip.getByRole("button", { name: /Sizing/ })).toHaveAttribute("aria-current", "true");
  await expect(slide).toContainText("Largest size every limit allows: 15.0% of the fund.");
  await expect(slide).toContainText("Educational tool. Not investment advice. Paper money only.");
});

test("Short switches to the other side, which the fund can't act on", async ({ page }) => {
  await page.goto("/pitches/mock-pitch-long?mock=ok");
  await page.getByRole("radiogroup", { name: "Side of the pitch" }).getByRole("radio", { name: "Short" }).click();
  await expect(page).toHaveURL(/\/pitches\/mock-pitch-short/);
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Short SYN0001");
  await expect(page.getByRole("complementary", { name: "Sources and sizing" })).toContainText("The fund can't act on this pitch: mandate version 1 allows no shorts.");
});

test("the research report makes a pitch", async ({ page }) => {
  await page.goto("/research/SYN0001?mock=ok");
  await expect(page.getByRole("note")).toContainText("Plain view.");
  await page.getByRole("navigation", { name: "Next steps" }).getByRole("button", { name: "Pitch it short" }).click();
  await expect(page).toHaveURL(/\/pitches\/mock-pitch-short/);
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Short SYN0001");
});

test("an unknown pitch says so", async ({ page }) => {
  await page.goto("/pitches/nope?mock=ok");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("No such pitch");
  await expect(page.getByRole("main").getByRole("link", { name: "See every pitch" })).toHaveAttribute("href", "/pitches");
});
