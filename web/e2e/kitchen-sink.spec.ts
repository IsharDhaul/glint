import { expect, test } from "@playwright/test";

test("kitchen sink: banner, theme, density and drawer", async ({ page }) => {
  await page.goto("/dev/kitchen-sink");
  await expect(page.getByTestId("synthetic-banner")).toBeVisible();

  const html = page.locator("html");
  await page.getByRole("radio", { name: "Light" }).click();
  await expect(html).toHaveAttribute("data-theme", "light");
  await page.getByRole("radio", { name: "Comfortable" }).click();
  await expect(html).toHaveAttribute("data-density", "comfortable");

  // Preferences survive a reload (applied before paint by the inline script).
  await page.reload();
  await expect(html).toHaveAttribute("data-theme", "light");
  await expect(html).toHaveAttribute("data-density", "comfortable");

  await page.getByRole("row", { name: /SYNA/ }).click();
  const drawer = page.getByRole("dialog");
  await expect(drawer).toContainText("Synthetic Alpha Holdings");
  await page.keyboard.press("Escape");
  await expect(drawer).toBeHidden();
});
