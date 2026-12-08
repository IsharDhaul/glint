import { expect, test } from "@playwright/test";

// WT-40: Lamplight's shared pieces on the kitchen sink (docs/design/HANDOFF.md).

test.beforeEach(async ({ page }) => {
  await page.goto("/dev/kitchen-sink");
});

test("the brand is the wordmark, in Cormorant Garamond; there is no logo mark", async ({ page }) => {
  const mark = page.getByTestId("lamplight").getByText("Glint", { exact: true }).first();
  await expect(mark).toBeVisible();
  expect(await mark.evaluate((el) => getComputedStyle(el).fontFamily)).toContain("Cormorant Garamond");
});

test("a figure moves only when its value changes, and lands on the new value", async ({ page }) => {
  const sink = page.getByTestId("lamplight");
  await expect(sink.getByText("$1.04M").first()).toBeVisible();
  await sink.getByRole("button", { name: "A new close lands" }).click();
  await expect(sink.getByText("$1.05M").first()).toBeVisible();
});

test("the sky is self-hosted and decorative; only headers carry the photo, the rest are cards", async ({ page }) => {
  const photos = page.locator("[data-backdrop] img");
  expect(await photos.count()).toBeGreaterThan(0);
  for (const src of await photos.evaluateAll((els) => els.map((el) => (el as HTMLImageElement).currentSrc || (el as HTMLImageElement).src)))
    expect(decodeURIComponent(src)).toContain("/sky/cliffs.jpg");
  for (const alt of await photos.evaluateAll((els) => els.map((el) => el.getAttribute("alt")))) expect(alt).toBe("");
  expect(await page.locator('[data-backdrop]:not([data-shade="header"]) img').count()).toBe(0);
  // The photo is screened onto the ground at 14% (DUNE.md §3).
  const photo = page.locator('[data-backdrop][data-shade="header"] img').first();
  expect(await photo.evaluate((el) => [getComputedStyle(el).opacity, getComputedStyle(el).mixBlendMode])).toEqual(["0.14", "screen"]);
  // The screen blend needs an opaque ground under it, inside an isolated band (WT-57 gotchas).
  const band = page.locator('[data-backdrop][data-shade="header"]').first();
  const [bg, isolation] = await band.evaluate((el) => [getComputedStyle(el).backgroundColor, getComputedStyle(el).isolation]);
  expect(isolation).toBe("isolate");
  expect(bg).not.toMatch(/\/ 0(\.\d+)?\)|rgba\(.*,\s*0(\.\d+)?\)|transparent/);
});

test("a preview is labelled, can be paused, and a dialog and a toast answer the user", async ({ page }) => {
  const sink = page.getByTestId("lamplight");
  await expect(sink.locator('[data-provenance="illustrative"]').filter({ hasText: "a recorded debate" })).toBeVisible();
  await sink.getByRole("button", { name: "Pause" }).click();
  await expect(sink.getByRole("button", { name: "Play" })).toBeVisible();

  await sink.getByRole("button", { name: "Show a toast" }).click();
  await expect(page.getByText("Added to fund watchlist")).toBeVisible();

  await sink.getByRole("button", { name: "Open a dialog" }).click();
  const dialog = page.getByRole("dialog", { name: "Change the mandate?" });
  await expect(dialog).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(dialog).toBeHidden();
});

test.describe("reduced motion", () => {
  test.use({ reducedMotion: "reduce" });
  test("a preview shows its final frame and offers no replay controls", async ({ page }) => {
    const sink = page.getByTestId("lamplight");
    await expect(sink.getByText("Portfolio manager approves 2.5%.")).toHaveClass(/text-ink/);
    await expect(sink.getByRole("button", { name: "Pause" })).toHaveCount(0);
  });
});

test("the slider is the user's hand: arrow keys move it and the value is announced", async ({ page }) => {
  const thumb = page.getByRole("slider", { name: "Growth, next 10 years" });
  await thumb.focus();
  await expect(thumb).toHaveAttribute("aria-valuetext", "9.0%");
  await page.keyboard.press("ArrowRight");
  await expect(thumb).toHaveAttribute("aria-valuetext", "9.5%");
});
