import { expect, test } from "@playwright/test";

test("home shows the synthetic build from mock mode", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Glint" })).toBeVisible();
  await expect(page.getByTestId("synthetic-banner")).toHaveText("SYNTHETIC DATA: NOT REAL COMPANIES");
  await expect(page.getByText("mock JSON (web/mocks)")).toBeVisible();
});
