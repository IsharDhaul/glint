import { expect, test } from "@playwright/test";

// The Lab (docs/design/HANDOFF.md §5, motion rule 3; WT-49): previews of what is being built
// next, each replaying a recording the engine made. Labelled, pausable, at most three loops,
// and the final frame under reduced motion. No request is made and no model is called.

test("three previews, each labelled Illustrative, saying what it still needs", async ({ page }) => {
  await page.goto("/lab?mock=ok");
  await expect(page.getByRole("heading", { level: 1, name: "Lab" })).toBeVisible();
  for (const name of ["Ask for a written report from the page", "Start a debate from the page", "A daily digest when the agents run on their own"]) {
    const preview = page.getByRole("region", { name });
    await expect(preview.locator('[data-provenance="illustrative"]')).toBeVisible();
    await expect(preview.getByRole("heading", { level: 3, name: "Before it ships" })).toBeVisible();
  }
  await expect(page.getByRole("region", { name: "Ask for a written report from the page" })).toContainText("a recorded report about SYN0001, a synthetic company");
});

test("reduced motion shows each preview's final frame, with no controls", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("/lab?mock=ok");
  const report = page.getByRole("region", { name: "Ask for a written report from the page" });
  await expect(report.locator('[data-written="true"]')).toHaveCount(8);
  await expect(report).toContainText("Catalysts");
  await expect(report).toContainText("Checked: every number in these words is one of the report's 85 figures (passed on attempt 1). Cost $0.08.");
  await expect(report.getByRole("button", { name: /Pause|Play|Replay/ })).toHaveCount(0);

  const debate = page.getByRole("region", { name: "Start a debate from the page" });
  await expect(debate.getByRole("list", { name: "The debate so far" }).getByRole("listitem")).toHaveCount(6);
  await expect(debate).toContainText("Waiting for your decision.");

  const digest = page.getByRole("region", { name: "A daily digest when the agents run on their own" });
  await expect(digest).toContainText("Digest 6 of 6");
  await expect(digest).toContainText("Fund value $");
});

test("a replay starts at the ask, moves on its own while on screen, and pauses", async ({ page }) => {
  await page.goto("/lab?mock=ok");
  const report = page.getByRole("region", { name: "Ask for a written report from the page" });
  await expect(report).toContainText("Write the report for SYN0001");
  await expect(report).toContainText("Nothing is spent until you ask.");
  await expect(report.locator('[data-written="true"]')).toHaveCount(1, { timeout: 6000 });
  await report.getByRole("button", { name: "Pause" }).click();
  const held = await report.locator('[data-written="true"]').count();
  await page.waitForTimeout(3000);
  await expect(report.locator('[data-written="true"]')).toHaveCount(held);
  await expect(report.getByRole("button", { name: "Play" })).toBeVisible();
});

test("the Lab makes no API call for its samples and never touches a model route", async ({ page }) => {
  const calls: string[] = [];
  page.on("request", (r) => {
    const url = new URL(r.url());
    if (url.pathname.startsWith("/api/")) calls.push(`${r.method()} ${url.pathname}`);
  });
  await page.goto("/lab?mock=ok");
  await expect(page.getByRole("region", { name: "Start a debate from the page" }).locator('[data-provenance="illustrative"]')).toBeVisible();
  await page.waitForTimeout(1500);
  expect(calls.filter((c) => c.startsWith("POST"))).toEqual([]);
  expect(calls.filter((c) => /room|research|usage|fund/.test(c))).toEqual([]);
});
