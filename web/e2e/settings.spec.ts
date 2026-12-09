import { expect, test } from "@playwright/test";

// Settings (docs/design/HANDOFF.md §5, WT-51): the mandate, autonomy, model budget, appearance
// and data. Reading the page calls no model; changing the mandate writes a new version.

test("the mandate lists every limit in plain words, with its version", async ({ page }) => {
  await page.goto("/settings?mock=ok");
  await expect(page.getByRole("heading", { level: 1, name: "Settings" })).toBeVisible();
  const limits = page.getByRole("list", { name: "Mandate limits" }).getByRole("listitem");
  await expect(limits).toHaveCount(8);
  await expect(limits.first()).toContainText("Most in one company");
  await expect(limits.first()).toContainText("15.0%");
  await expect(limits.last()).toContainText("Short positions");
  await expect(limits.last()).toContainText("Not allowed");
  await expect(page.getByRole("list", { name: "Trading costs assumed" }).getByRole("listitem")).toHaveCount(2);
  await expect(page.getByRole("region", { name: "Mandate" })).toContainText("Version 1, set 2026-01-02.");
});

test("changing the mandate checks each field and sets a new version", async ({ page }) => {
  await page.goto("/settings?mock=ok");
  await page.getByRole("button", { name: "Change the mandate" }).click();
  const dialog = page.getByRole("dialog");
  const set = dialog.getByRole("button", { name: "Set version 2" });
  await expect(set).toBeDisabled(); // nothing changed yet
  const one = dialog.getByLabel(/Most in one company/);
  await expect(one).toHaveValue("15");
  await one.fill("0");
  await set.click();
  await expect(dialog.getByText("Enter a percentage above 0 and up to 100.")).toBeVisible();
  await expect(one).toHaveAttribute("aria-invalid", "true");
  await one.fill("12.5");
  await set.click();
  await expect(dialog).toBeHidden();
  const mandate = page.getByRole("region", { name: "Mandate" });
  await expect(mandate.getByRole("list", { name: "Mandate limits" }).getByRole("listitem").first()).toContainText("12.5%");
  await expect(mandate).toContainText("Version 2, set");
});

test("autonomy is locked, the budget shows spend against the cap, and data names the build", async ({ page }) => {
  await page.goto("/settings?mock=ok");
  const autonomy = page.getByRole("region", { name: "Autonomy" });
  await expect(autonomy.getByRole("img", { name: "Mode: you approve every trade" })).toBeVisible();
  await expect(autonomy).toContainText("aren't built yet");
  await expect(autonomy.getByRole("link", { name: "Open the agent room" })).toHaveAttribute("href", "/fund/room");

  const budget = page.getByRole("region", { name: "Model budget" });
  await expect(budget).toContainText("$0.11 of $50.00");
  await expect(budget.getByRole("img", { name: /of the monthly budget spent/ })).toBeVisible();
  await expect(budget).toContainText("Cap for one run $1.00");
  await expect(budget).toContainText("Debates $0.11");

  const data = page.getByRole("list", { name: "Data" }).getByRole("listitem");
  await expect(data).toHaveCount(6);
  await expect(data.first()).toContainText("synthetic");
  await expect(data.last()).toContainText("glint user backup");
});

test("Reduce motion is a checkbox in the bar's Settings menu, the same choice as the switch on this page", async ({ page }) => {
  await page.goto("/settings?mock=ok");
  const html = page.locator("html");
  const menu = page.getByRole("banner").getByRole("button", { name: "Settings" });
  await menu.click();
  // An on/off setting is a checkbox; the two row densities above it stay a pair of radios.
  const item = page.getByRole("menuitemcheckbox", { name: /Reduce motion/ });
  await expect(item).toHaveAttribute("aria-checked", "false");
  await expect(page.getByRole("menuitemradio")).toHaveCount(2);
  await item.click();
  await expect(html).toHaveAttribute("data-motion", "reduce");
  await expect(page.getByRole("switch", { name: "Reduce motion" })).toHaveAttribute("aria-checked", "true");
  // By keyboard: open, move to the item, press Enter; it turns off again and focus returns to the button.
  await menu.focus();
  await page.keyboard.press("ArrowDown");
  await expect(page.getByRole("menuitemradio").first()).toBeFocused();
  await page.keyboard.press("ArrowDown");
  await page.keyboard.press("ArrowDown");
  await expect(page.getByRole("menuitemcheckbox", { name: /Reduce motion/ })).toBeFocused();
  await expect(page.getByRole("menuitemcheckbox", { name: /Reduce motion/ })).toHaveAttribute("aria-checked", "true");
  await page.keyboard.press("Enter");
  await expect(html).not.toHaveAttribute("data-motion", "reduce");
  await expect(page.getByRole("switch", { name: "Reduce motion" })).toHaveAttribute("aria-checked", "false");
  await expect(menu).toBeFocused();
});

test("row density changes here and sticks", async ({ page }) => {
  await page.goto("/settings?mock=ok");
  await page.getByRole("radiogroup", { name: "Row density" }).getByRole("radio", { name: "Roomy" }).click();
  await expect(page.locator("html")).toHaveAttribute("data-density", "comfortable");
  await page.reload();
  await expect(page.locator("html")).toHaveAttribute("data-density", "comfortable");
});
