import { expect, test, type Locator } from "@playwright/test";
import lz from "lz-string";

/** The tooltip text of a null glyph ("—" / "n/m") in the panel, after focusing it. */
async function reasonOf(glyph: Locator): Promise<string> {
  const trigger = glyph.locator("xpath=ancestor::span[@tabindex='0'][1]");
  await trigger.focus();
  const id = await trigger.getAttribute("aria-describedby");
  return (await glyph.page().locator(`[id="${id}"]`).textContent()) ?? "";
}

test("null comparisons show — or n/m with the reason from NearMiss.note (CONTRACT #18)", async ({ page }) => {
  // A ratio vs-median filter: the mock has no sector medians, so every near miss carries a note,
  // NEGATIVE_DENOMINATOR ("n/m") or SMALL_PEER_GROUP ("—"), as the engine would for those cases.
  const screen = {
    dsl_version: 1,
    name: "Note check",
    filters: {
      op: "and",
      children: [
        { metric: "roic", cmp: "gte", value: 0.15, missing: "fail" },
        { metric: "pe_ttm", cmp: "vs_sector_median_lte", value: 0.8, missing: "fail" },
      ],
    },
    limit: 100,
    near_misses: true,
  };
  await page.goto(`/?mock=ok&s=${lz.compressToEncodedURIComponent(JSON.stringify(screen))}`);
  const panel = page.getByRole("region", { name: "Near misses" });
  await expect(panel.getByRole("listitem").first()).toBeVisible();

  const nm = panel.getByText("n/m", { exact: true }).first();
  await expect(nm).toBeVisible();
  expect(await reasonOf(nm)).toContain("NEGATIVE_DENOMINATOR");

  const dash = panel.getByText("—", { exact: true }).first();
  await expect(dash).toBeVisible();
  expect(await reasonOf(dash)).toMatch(/SMALL_PEER_GROUP|MISSING_INPUT|NOT_APPLICABLE_SECTOR|INSUFFICIENT_HISTORY/);
  expect(await reasonOf(dash)).not.toContain("no reason given");
});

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
