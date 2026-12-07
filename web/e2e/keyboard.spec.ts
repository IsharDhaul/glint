import { expect, test } from "@playwright/test";

// "Every flow works by keyboard" (docs/design/HANDOFF.md §7), on the pages built after the
// screener: the pitch canvas, saved screens and settings. Each control is reached with Tab,
// worked with Enter, Space, arrows or Esc, and shows the focus ring.

test("pitch: the slide strip is reachable and worked from the keyboard", async ({ page }) => {
  await page.goto("/pitches/mock-pitch-long?mock=ok");
  const strip = page.getByRole("navigation", { name: "Slides" });
  const thesis = strip.getByRole("button", { name: /Thesis/ });
  await thesis.focus();
  await expect(thesis).toBeFocused();
  expect(await thesis.evaluate((el) => getComputedStyle(el).boxShadow)).not.toBe("none");
  await page.keyboard.press("Enter");
  await expect(thesis).toHaveAttribute("aria-current", "true");
  await page.keyboard.press("Tab");
  await expect(strip.getByRole("button", { name: /Variant view/ })).toBeFocused();
  await page.keyboard.press("Space");
  await expect(page.getByRole("region", { name: "Slide", exact: true }).getByRole("heading")).toHaveText("Variant view: against its peers");
});

test("saved: a screen is picked, and the delete dialog opened and left, without a mouse", async ({ page }) => {
  await page.goto("/saved?mock=ok");
  const row = page.getByRole("list", { name: "Saved screens" }).getByRole("button", { name: /Dilution watch/ });
  await row.focus();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("heading", { level: 2, name: "Dilution watch (red flags), run by run" })).toBeVisible();
  const del = page.getByRole("button", { name: "Delete", exact: true });
  await del.focus();
  await page.keyboard.press("Enter");
  const dialog = page.getByRole("dialog");
  await expect(dialog.getByLabel("Screen name")).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(dialog).toBeHidden();
  await expect(del).toBeFocused(); // focus returns to what opened the dialog
});

test("settings: the mandate form is filled and sent with the keyboard alone", async ({ page }) => {
  await page.goto("/settings?mock=ok");
  const change = page.getByRole("button", { name: "Change the mandate" });
  await change.focus();
  await page.keyboard.press("Enter");
  const dialog = page.getByRole("dialog");
  const one = dialog.getByLabel(/Most in one company/);
  await one.focus();
  await page.keyboard.press("ControlOrMeta+a");
  await page.keyboard.type("10");
  await page.keyboard.press("Enter"); // Enter in a field submits the form
  await expect(dialog).toBeHidden();
  await expect(page.getByRole("list", { name: "Mandate limits" }).getByRole("listitem").first()).toContainText("10.0%");
  await expect(change).toBeFocused();
});
