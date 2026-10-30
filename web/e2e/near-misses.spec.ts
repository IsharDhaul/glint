import { expect, test } from "@playwright/test";

test.beforeEach(async ({ page }) => {
  await page.goto("/?mock=ok");
  await page.getByRole("button", { name: "Presets" }).click();
  await page.getByRole("menuitem", { name: /Quality compounders/ }).click();
  await expect(page.getByRole("region", { name: "Near misses" })).toBeVisible();
});

test("rows show the failed filter, the value, the threshold and the gap", async ({ page }) => {
  const panel = page.getByRole("region", { name: "Near misses" });
  const first = panel.getByRole("listitem").first();
  await expect(first).toContainText("failed");
  await expect(first).toContainText("vs ");
  await expect(panel).toContainText("away");
});

test("filter chips narrow the list to one failed filter", async ({ page }) => {
  const panel = page.getByRole("region", { name: "Near misses" });
  const chips = panel.getByRole("group", { name: "Show near misses for" }).getByRole("button");
  await expect(chips.first()).toBeVisible();
  const all = await panel.getByRole("listitem").count();
  await chips.nth(1).click();
  await expect(chips.nth(1)).toHaveAttribute("aria-pressed", "true");
  const label = ((await chips.nth(1).textContent()) ?? "").split(" · ")[0] ?? "";
  const rows = panel.getByRole("listitem");
  expect(await rows.count()).toBeLessThan(all);
  for (const text of await rows.allTextContents()) expect(text).toContain(label);
  await chips.first().click();
  await expect(rows).toHaveCount(all);
});

test("the ticker button opens the drawer, and near misses can be switched off", async ({ page }) => {
  const panel = page.getByRole("region", { name: "Near misses" });
  const btn = panel.getByRole("button", { name: /^Open SYN/ }).first();
  const ticker = (await btn.textContent())?.trim() ?? "";
  await btn.click();
  await expect(page.getByRole("dialog")).toContainText(ticker);
  await page.keyboard.press("Escape");

  await panel.getByRole("checkbox", { name: "Compute near misses" }).uncheck();
  await expect(panel).toContainText("Near misses are off for this screen.");
});
